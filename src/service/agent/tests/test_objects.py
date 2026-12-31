"""
SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.

SPDX-License-Identifier: Apache-2.0
"""
# pylint: disable=protected-access

import asyncio
import datetime
import threading
import time
import types
import unittest
from typing import ClassVar, List, cast
from unittest import mock

from src.service.agent import objects
from src.utils.job import jobs
from src.utils.job import jobs_base


class _FakeMetrics:
    """Minimal metrics recorder used by WebsocketWorker.finish_current_job."""

    def send_histogram(self, **kwargs):
        _ = kwargs


class _FakeWorkflowJob(jobs.WorkflowJob):
    """Workflow job test double that records failure handling messages."""

    failure_messages: ClassVar[List[str]] = []

    @classmethod
    def _get_job_id(cls, values):
        return values.get('job_id', 'fake-job')

    def execute(self, context: jobs.JobExecutionContext,
                progress_writer, progress_iter_freq: datetime.timedelta = \
                    datetime.timedelta(seconds=15)) -> jobs.JobResult:
        _ = context
        _ = progress_writer
        _ = progress_iter_freq
        return jobs.JobResult()

    def handle_failure(self, context: jobs.JobExecutionContext, error: str):
        _ = context
        self.failure_messages.append(error)


class _FakeNonWorkflowJob:
    """Non-workflow job double: not a jobs.WorkflowJob, so handle_failure is skipped."""

    def get_metadata(self):
        return {}

    def __str__(self):
        return '(type=_FakeNonWorkflowJob, id=fake-job)'


class WebsocketWorkerRunJobsTest(unittest.TestCase):
    """Regression tests for WebsocketWorker.run_jobs failure handling."""

    def setUp(self):
        _FakeWorkflowJob.failure_messages = []

    def _worker_with_current_job(self):
        worker = objects.WebsocketWorker.__new__(objects.WebsocketWorker)
        worker.context = cast(jobs.JobExecutionContext, types.SimpleNamespace())
        worker._worker_metrics = _FakeMetrics()
        worker._result = None
        worker._result_ready = threading.Event()
        worker._task_cred_values = set()
        worker._task_uuid = None
        worker.should_stop = False
        worker.run = mock.Mock()
        job = _FakeWorkflowJob(
            workflow_id='test-workflow',
            workflow_uuid='a7cce9b153fd4e33b0ad363eed207316')
        worker._current_job = objects.CurrentJobContext(
            workflow=None,
            log_redis=None,
            job=job,
            start_time=time.time())
        return worker

    def test_message_too_big_disconnect_marks_current_workflow_job_failed(self):
        worker = self._worker_with_current_job()
        worker.handle_events = mock.AsyncMock(
            side_effect=objects.fastapi.WebSocketDisconnect(code=1009))

        asyncio.run(worker.run_jobs('test-backend'))

        self.assertEqual(_FakeWorkflowJob.failure_messages, [objects.MESSAGE_TOO_BIG_FAILURE])
        self.assertEqual(worker._result, jobs_base.JobResult(
            status=jobs_base.JobStatus.FAILED_NO_RETRY,
            message=objects.MESSAGE_TOO_BIG_FAILURE))
        self.assertIsNone(worker._current_job)

    def test_failed_no_retry_without_message_gets_fallback_failure_message(self):
        worker = self._worker_with_current_job()
        message_json = {
            'type': objects.backend_messages.MessageType.JOB_STATUS.value,
            'body': {
                'status': jobs_base.JobStatus.FAILED_NO_RETRY.value,
                'message': None,
            },
        }

        asyncio.run(worker.handle_message(message_json, 'test-backend'))

        expected_message = \
            '(type=_FakeWorkflowJob, id=fake-job) returned FAILED_NO_RETRY without ' +\
            'an error message'
        self.assertEqual(_FakeWorkflowJob.failure_messages, [expected_message])
        self.assertEqual(worker._result, jobs_base.JobResult(
            status=jobs_base.JobStatus.FAILED_NO_RETRY,
            message=expected_message))
        self.assertIsNone(worker._current_job)

    def test_successful_job_skips_failure_handling(self):
        # A non-FAILED_NO_RETRY result must not trigger failure handling.
        worker = self._worker_with_current_job()
        worker.handle_failure = mock.AsyncMock()

        result = jobs_base.JobResult(status=jobs_base.JobStatus.SUCCESS)
        asyncio.run(worker.finish_current_job(result))

        worker.handle_failure.assert_not_called()
        self.assertEqual(_FakeWorkflowJob.failure_messages, [])
        self.assertEqual(worker._result, result)
        self.assertIsNone(worker._current_job)

    def test_failed_no_retry_non_workflow_job_skips_handle_failure(self):
        # FAILED_NO_RETRY on a non-workflow job must not trigger handle_failure.
        worker = self._worker_with_current_job()
        worker._current_job = objects.CurrentJobContext(
            workflow=None,
            log_redis=None,
            job=cast(jobs.FrontendJob, _FakeNonWorkflowJob()),
            start_time=time.time())
        worker.handle_failure = mock.AsyncMock()

        result = jobs_base.JobResult(
            status=jobs_base.JobStatus.FAILED_NO_RETRY, message='backend failed')
        asyncio.run(worker.finish_current_job(result))

        worker.handle_failure.assert_not_called()
        self.assertEqual(worker._result, result)
        self.assertIsNone(worker._current_job)


class WebsocketWorkerHandleJobTest(unittest.TestCase):
    """handle_job loads only the workflow row for a workflow job."""

    JOB_SPEC = {
        'job_type': 'CreateGroup', 'super_type': 'frontend', 'backend': 'back',
        'group_name': 'g1', 'workflow_id': 'test-workflow-1',
        'workflow_uuid': 'a7cce9b153fd4e33b0ad363eed207316', 'user': 'alice',
        'k8s_resources': [{'kind': 'Pod'}],
        'job_id': 'a7cce9b153fd4e33b0ad363eed207316-g1-submit', 'job_uuid': 'job-uuid-x'}

    def _worker(self):
        worker = objects.WebsocketWorker.__new__(objects.WebsocketWorker)
        worker._current_job = None
        worker.redis_client = mock.Mock()
        worker.redis_client.incr.return_value = 1
        worker.redis_client.get.return_value = b'job-uuid-x'
        worker.context = cast(jobs.JobExecutionContext, types.SimpleNamespace(
            postgres=mock.Mock()))
        worker.context.postgres.get_workflow_configs.return_value = types.SimpleNamespace(
            max_retry_per_job=5)
        worker._progress_writer = mock.Mock()
        worker._progress_iter_freq = datetime.timedelta(seconds=15)
        worker.websocket = mock.Mock()
        worker.websocket.send_bytes = mock.AsyncMock()
        return worker

    def test_workflow_job_fetches_workflow_without_groups(self):
        worker = self._worker()
        workflow_obj = types.SimpleNamespace(logs='redis://localhost:6379/0',
                                             workflow_id='test-workflow-1', user='alice')
        with mock.patch.object(objects.workflow.Workflow, 'fetch_from_db',
                               return_value=workflow_obj) as mock_fetch, \
             mock.patch.object(jobs.CreateGroup, 'prepare_execute', return_value=(True, '')):
            asyncio.run(worker.handle_job(self.JOB_SPEC))
        mock_fetch.assert_called_once()
        self.assertIs(mock_fetch.call_args.kwargs.get('fetch_groups'), False)
        self.assertIs(worker._current_job.workflow, workflow_obj)
        worker.websocket.send_bytes.assert_awaited_once()


if __name__ == '__main__':
    unittest.main()
