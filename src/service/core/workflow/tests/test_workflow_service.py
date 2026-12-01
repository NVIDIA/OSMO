# SPDX-FileCopyrightText: Copyright (c) 2025-2026 NVIDIA CORPORATION. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0

"""
Functional tests for APIs defined in workflow_service.py
"""

import concurrent.futures
import copy
import logging
import os
import tempfile
import threading
from typing import Any, IO
from unittest import mock

from fastapi import testclient
import requests  # type: ignore

from src.service.agent import helpers as agent_service_helpers
from src.service.core import service
from src.service.core.workflow import helpers, objects
from src.tests.common import fixtures, runner
from src.tests.common.registry import registry
from src.utils import configmap_state, connectors
from src.utils.connectors import postgres
from src.utils.job import workflow
from src.utils import backend_messages


logger = logging.getLogger(__name__)


class WorkflowServiceTestCase(
    fixtures.SslProxyFixture,
    fixtures.PostgresFixture,
    fixtures.PostgresTestIsolationFixture,
    fixtures.RedisStorageFixture,
    fixtures.DockerRegistryFixture,
    fixtures.OsmoTestFixture,
):
    """
    Functional tests for APIs defined in workflow_service.py
    """

    TEST_IMAGE_NAME = 'test_image'

    client: testclient.TestClient
    config_file: IO[str]
    service_auth_file: IO[str]
    reconciliation_state_directory: tempfile.TemporaryDirectory[str]
    reconciliation_state_environment: Any
    test_image_digest: str

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.service_auth_file = fixtures.create_service_auth_file()
        cls.addClassCleanup(cls.service_auth_file.close)
        cls.config_file = fixtures.create_configmap_file()
        cls.addClassCleanup(cls.config_file.close)
        cls.reconciliation_state_directory = tempfile.TemporaryDirectory(  # pylint: disable=consider-using-with
        )
        cls.addClassCleanup(cls.reconciliation_state_directory.cleanup)
        cls.reconciliation_state_environment = mock.patch.dict(
            os.environ,
            {'OSMO_RECONCILIATION_STATE_FILE': os.path.join(
                cls.reconciliation_state_directory.name, 'checkpoint.json')},
        )
        cls.reconciliation_state_environment.start()
        cls.addClassCleanup(cls.reconciliation_state_environment.stop)

        # Setup the service application and correponding TestClient
        service.configure_app(
            service.app,
            objects.WorkflowServiceConfig(
                log_file=None,
                postgres_host=cls.postgres_container.get_container_host_ip(),
                postgres_port=cls.postgres_container.get_database_port(),
                postgres_password=cls.postgres_container.password,
                postgres_database_name=cls.postgres_container.dbname,
                postgres_user=cls.postgres_container.username,
                postgres_pool_maxconn=10,
                redis_host=cls.redis_container.get_container_host_ip(),
                redis_port=cls.redis_container.get_exposed_port(cls.redis_params.port),
                redis_password=cls.redis_params.password,
                redis_db_number=cls.redis_params.db_number,
                redis_tls_enable=False,
                method='dev',
                config_file=cls.config_file.name,
                service_auth_file=cls.service_auth_file.name,
            ),
        )
        # Share one ASGI event loop across request threads, as a server worker does.
        cls.client = cls.enterClassContext(testclient.TestClient(service.app))

        # Create a test image
        cls.test_image_digest = cls.registry_container.create_image(cls.TEST_IMAGE_NAME)

    def create_backend(self, backend_name: str):
        postgres_connector = postgres.PostgresConnector.get_instance()
        snapshot = copy.deepcopy(configmap_state.require_snapshot())
        snapshot['backends'][backend_name] = {
            'k8s_namespace': 'test_k8s_namespace',
            'node_conditions': {'prefix': 'test_prefix/'},
        }
        configmap_state.set_parsed_configs(snapshot)
        message = backend_messages.InitBody(
            k8s_uid='test_k8s_uid',
            k8s_namespace='test_k8s_namespace',
            version='test_version',
            node_condition_prefix='test_prefix/',
        )
        agent_service_helpers.create_backend(
            postgres_connector,
            backend_name,
            message,
        )

    def create_pool(
        self,
        pool_name: str,
        backend_name: str,
        platform_name: str,
    ):
        snapshot = copy.deepcopy(configmap_state.require_snapshot())
        snapshot['pools'][pool_name] = connectors.Pool(
            name=pool_name,
            backend=backend_name,
            platforms={
                platform_name: connectors.Platform(),
            },
        ).model_dump()
        configmap_state.set_parsed_configs(snapshot)

    def create_workflow_template(self, platform_name: str) -> workflow.TemplateSpec:
        # SSL Proxy is used to access the registry from the workflow service
        registry_url = self.ssl_proxy.get_endpoint(
            registry.REGISTRY_NAME, registry.REGISTRY_PORT)

        return workflow.TemplateSpec(
            file=f'''workflow:
  name: test_workflow
  resources:
    default:
      cpu: 1
      memory: 1Gi
      storage: 1Gi
      platform: {platform_name}
  tasks:
  - name: task1
    image: {f'{registry_url}/{self.TEST_IMAGE_NAME}'}
    command: [sh]
    args: [/tmp/run.sh]
    files:
    - contents: |
        echo "task 1"
      path: /tmp/run.sh
  - name: task2
    image: {f'{registry_url}/{self.TEST_IMAGE_NAME}'}
    command: [sh]
    args: [/tmp/run.sh]
    files:
    - contents: |
        echo "task 2"
      path: /tmp/run.sh
    inputs:
    - task: task1
''',
        )

    def test_pool_resources_preserve_configmap_maintenance_booleans(self):
        backend_name = 'maintenance-backend'
        self.create_backend(backend_name)
        snapshot = copy.deepcopy(configmap_state.require_snapshot())
        snapshot['pools'].update({
            'maintenance-pool': {
                'backend': backend_name,
                'enable_maintenance': True,
                'platforms': {'gpu': {}},
            },
            'online-pool': {
                'backend': backend_name,
                'enable_maintenance': False,
                'platforms': {'gpu': {}},
            },
        })
        configmap_state.set_parsed_configs(snapshot)

        response = helpers.get_pool_resources()

        statuses = {pool.pool: pool.status for pool in response.pools}
        self.assertEqual(
            statuses['maintenance-pool'], connectors.PoolStatus.MAINTENANCE)
        self.assertEqual(statuses['online-pool'], connectors.PoolStatus.ONLINE)

    def is_workflow_job_in_queue(self, job_key: str) -> bool:
        """
        Given a job key, check that the job is in the queue via Redis.

        Args:
            job_key (str): The UUID of the job to check for
        """
        logger.info('Checking if job %s is in queue', job_key)
        redis_client = self.redis_container.get_client()
        return redis_client.get(job_key) is not None

    def submit_image(self, pool_name: str, platform_name: str,
                     image: str, workflow_name: str):
        """ Submits a single-task workflow that runs the given image. """
        workflow_template = workflow.TemplateSpec(
            file=f'''workflow:
  name: {workflow_name}
  resources:
    default:
      cpu: 1
      memory: 1Gi
      storage: 1Gi
      platform: {platform_name}
  tasks:
  - name: task1
    image: {image}
    command: [sh]
    args: ["-c", "echo hello"]
''',
        )
        return self.client.post(
            f'/api/pool/{pool_name}/workflow',
            json=workflow_template.model_dump(),
        )

    def test_submit_workflow_with_an_unresolvable_tag_reports_image_not_found(self):
        pool_name = 'test_pool_missing_tag'
        backend_name = 'test_backend_missing_tag'
        platform_name = 'test_platform_missing_tag'
        self.create_backend(backend_name)
        self.create_pool(pool_name, backend_name, platform_name)
        registry_url = self.ssl_proxy.get_endpoint(
            registry.REGISTRY_NAME, registry.REGISTRY_PORT)

        response = self.submit_image(
            pool_name, platform_name,
            f'{registry_url}/{self.TEST_IMAGE_NAME}:no-such-tag',
            'missing_tag_workflow')

        self.assertEqual(response.status_code, 400)
        payload = response.json()
        self.assertEqual(payload['error_code'], 'IMAGE_NOT_FOUND')
        self.assertIn('Could not resolve image tag', payload['message'])
        self.assertIn('no-such-tag', payload['message'])
        self.assertNotIn('Unable to authenticate', payload['message'])
        workflow_obj = workflow.Workflow.fetch_from_db(
            postgres.PostgresConnector.get_instance(), payload['workflow_id'])
        self.assertEqual(workflow_obj.workflow_name, 'missing_tag_workflow')
        self.assertEqual(workflow_obj.status, workflow.WorkflowStatus.FAILED_SUBMISSION)
        self.assertEqual(workflow_obj.failure_message, payload['message'])

    def test_submit_registry_timeout_reports_the_saved_workflow_id(self):
        self.create_backend('test_backend_timeout')
        self.create_pool('test_pool_timeout', 'test_backend_timeout', 'test_platform_timeout')

        with mock.patch('src.lib.utils.common.requests.head',
                        side_effect=requests.exceptions.Timeout('registry timed out')):
            response = self.submit_image(
                'test_pool_timeout', 'test_platform_timeout',
                'registry.example.com/team/app:1', 'timeout_workflow')

        self.assertEqual(response.status_code, 400)
        payload = response.json()
        self.assertEqual(payload['error_code'], 'REGISTRY_UNAVAILABLE')
        self.assertIn('registry timed out', payload['message'])
        workflow_obj = workflow.Workflow.fetch_from_db(
            postgres.PostgresConnector.get_instance(), payload['workflow_id'])
        self.assertEqual(workflow_obj.workflow_name, 'timeout_workflow')
        self.assertEqual(workflow_obj.status, workflow.WorkflowStatus.FAILED_SUBMISSION)
        self.assertEqual(workflow_obj.failure_message, payload['message'])

    def test_submit_workflow_resolves_the_same_repository_by_digest(self):
        pool_name = 'test_pool_digest'
        backend_name = 'test_backend_digest'
        platform_name = 'test_platform_digest'
        self.create_backend(backend_name)
        self.create_pool(pool_name, backend_name, platform_name)
        registry_url = self.ssl_proxy.get_endpoint(
            registry.REGISTRY_NAME, registry.REGISTRY_PORT)

        response = self.submit_image(
            pool_name, platform_name,
            f'{registry_url}/{self.TEST_IMAGE_NAME}@{self.test_image_digest}',
            'digest_workflow')

        self.assertEqual(response.status_code, 200, response.json())

    def test_submit_workflow_success(self):
        # Arrange
        pool_name = 'test_pool'
        backend_name = 'test_backend'
        platform_name = 'test_platform'
        self.create_backend(backend_name)
        self.create_pool(pool_name, backend_name, platform_name)
        workflow_template = self.create_workflow_template(platform_name)

        # Act
        response = self.client.post(
            f'/api/pool/{pool_name}/workflow',
            json=workflow_template.model_dump(),
        )

        # Assert
        self.assertEqual(response.status_code, 200)
        self.assertIn('name', response.json())
        db = postgres.PostgresConnector.get_instance()
        workflow_obj = workflow.Workflow.fetch_from_db(
            db, response.json()['name'],
        )
        self.assertEqual(workflow_obj.status, workflow.WorkflowStatus.PENDING)
        self.assertTrue(
            self.is_workflow_job_in_queue(f'dedupe:{workflow_obj.workflow_uuid}-submit'),
        )

        # Verify groups and tasks were batch-inserted
        self.assertEqual(len(workflow_obj.groups), 2)
        total_tasks = sum(len(g.tasks) for g in workflow_obj.groups)
        self.assertEqual(total_tasks, 2)

    def test_concurrent_requests_exceed_pool_size(self):
        """
        Test that the service handles concurrent requests exceeding the
        connection pool size (postgres_pool_maxconn is set to 10 in fixture).

        This test sends 20 concurrent requests simultaneously to verify
        the ThreadedConnectionPool correctly queues requests when all
        connections are in use.
        """
        # Arrange
        pool_name = 'test_pool_concurrent'
        backend_name = 'test_backend_concurrent'
        platform_name = 'test_platform_concurrent'
        self.create_backend(backend_name)
        self.create_pool(pool_name, backend_name, platform_name)

        num_concurrent_requests = 20
        results = []
        errors = []
        barrier = threading.Barrier(num_concurrent_requests)

        def submit_workflow(request_id: int):
            """Submit a workflow and return the response."""
            try:
                # Wait for all threads to be ready before making requests
                barrier.wait(timeout=10)

                # Create a unique workflow template for each request
                registry_url = self.ssl_proxy.get_endpoint(
                    registry.REGISTRY_NAME, registry.REGISTRY_PORT)

                workflow_template = workflow.TemplateSpec(
                    file=f'''workflow:
  name: concurrent_test_workflow_{request_id}
  resources:
    default:
      cpu: 1
      memory: 1Gi
      storage: 1Gi
      platform: {platform_name}
  tasks:
  - name: task1
    image: {registry_url}/{self.TEST_IMAGE_NAME}
    command: [sh]
    args: ["-c", "echo 'request {request_id}'"]
''',
                )

                response = self.client.post(
                    f'/api/pool/{pool_name}/workflow',
                    json=workflow_template.model_dump(),
                )
                return (request_id, response.status_code, response.json())
            except Exception as e: # pylint: disable=broad-exception-caught
                return (request_id, None, str(e))

        # Act - Submit all requests concurrently using ThreadPoolExecutor
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=num_concurrent_requests
        ) as executor:
            futures = [
                executor.submit(submit_workflow, i)
                for i in range(num_concurrent_requests)
            ]

            for future in concurrent.futures.as_completed(futures):
                result = future.result()
                results.append(result)
                if result[1] != 200:
                    errors.append(result)

        # Assert - All requests should succeed
        logger.info(
            'Concurrent request results: %d successful, %d failed',
            len([r for r in results if r[1] == 200]),
            len(errors),
        )

        for error in errors:
            logger.error(
                'Request %d failed with status %s: %s',
                error[0], error[1], error[2],
            )

        self.assertEqual(
            len(results),
            num_concurrent_requests,
            f'Expected {num_concurrent_requests} results, got {len(results)}',
        )
        self.assertEqual(
            len(errors),
            0,
            f'Expected 0 errors, got {len(errors)}: {errors}',
        )

        # Verify all workflows were created successfully
        successful_workflows = [r for r in results if r[1] == 200]
        self.assertEqual(
            len(successful_workflows),
            num_concurrent_requests,
            f'Expected {num_concurrent_requests} successful workflows',
        )

        # Verify each workflow is in PENDING status with correct group/task counts
        db = postgres.PostgresConnector.get_instance()
        for request_id, status_code, response_json in successful_workflows:
            self.assertEqual(
                status_code,
                200,
                f'Workflow {request_id} should have status code 200, got {status_code}',
            )
            workflow_obj = workflow.Workflow.fetch_from_db(
                db, response_json['name'],
            )
            self.assertEqual(
                workflow_obj.status,
                workflow.WorkflowStatus.PENDING,
                f'Workflow {request_id} should be in PENDING status',
            )
            # Verify batch insert produced exactly 1 group with 1 task (no duplicates)
            self.assertEqual(
                len(workflow_obj.groups),
                1,
                f'Workflow {request_id} should have exactly 1 group, '
                f'got {len(workflow_obj.groups)}',
            )
            self.assertEqual(
                len(workflow_obj.groups[0].tasks),
                1,
                f'Workflow {request_id} group should have exactly 1 task',
            )


if __name__ == '__main__':
    runner.run_test()
