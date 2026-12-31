..
  SPDX-FileCopyrightText: Copyright (c) 2025 NVIDIA CORPORATION & AFFILIATES. All rights reserved.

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

.. _workflow_submission:

===================
Workflow Submission
===================

OSMO offers two flexible ways to submit workflows: through the **Web UI** for quick, visual submissions,
or via the **CLI** for advanced features and automation. Choose the method that best fits your needs.

.. grid:: 1 1 2 2
    :gutter: 3

    .. grid-item-card:: 🌐 Web Browser
        :link: submit_web_ui
        :link-type: ref

        Quick and intuitive. Perfect for getting started, prototyping, and monitoring workflows
        through a visual interface.

    .. grid-item-card:: 💻 Command Line
        :link: submit_cli
        :link-type: ref

        Powerful and script-able. Essential for uploading local files, automating submissions,
        and integrating with CI/CD pipelines.

----

.. _submit_web_ui:

Submit via Web UI
=================

The Web UI provides the fastest way to submit and monitor workflows with an intuitive interface.

**When to use:**

* ✅ Your workflow doesn't require local files from your machine
* ✅ You prefer point-and-click interactions

1. Select **Submit workflow** (the **+** button in the top bar).
2. Drop the workflow YAML file into the panel, or select **Start with blank editor** and paste the YAML.
3. Choose a **Target Pool** and review the **Priority Level**.
4. Select **Preview** to review the workflow, then **Submit**.

.. image:: ../tutorials/hello_world/ui_hello_world.png
  :alt: Hello World YAML in the editor with a target pool and normal priority selected
  :align: center
  :width: 100%

.. seealso::

   Try the :ref:`Hello World tutorial <tutorials_hello_world>` for a guided walk-through
   of submitting your first workflow via the Web UI.

----

.. _submit_cli:

Submit via CLI
==============

The CLI unlocks advanced submission capabilities, especially for workflows that use local files
or require automation.

**When to use:**

* ✅ You need to upload **local files or directories** to your workflow
* ✅ You want to automate workflow submissions in scripts or CI/CD pipelines
* ✅ You need to continuously sync local changes to running tasks
* ✅ You prefer working from the terminal

.. note::

   For CLI installation and setup, see :ref:`cli_install`.

Basic Submission
----------------

Submit a workflow from a YAML file:

.. code-block:: bash

   $ osmo workflow submit my_workflow.yaml

   Workflow submit successful.
   Workflow ID        - my-workflow-1
   Workflow Overview  - https://osmo.example.com/workflows/my-workflow-1

CLI-Exclusive Features
----------------------

.. important::

   The following capabilities are **only available via CLI** and cannot be done through the Web UI.

Uploading Local Files
~~~~~~~~~~~~~~~~~~~~~

**Files** can be injected directly into tasks using the ``files`` field with ``localpath``:

.. code-block:: yaml

   tasks:
   - name: train
     image: pytorch/pytorch
     command: ["python"]
     args: ["/workspace/train.py"]
     files:
     - localpath: scripts/train.py       # Local file from your machine
       path: /workspace/train.py         # Destination in the container

.. code-block:: bash

   $ osmo workflow submit training.yaml
   # The CLI automatically uploads scripts/train.py during submission

.. seealso::

   See :ref:`workflow_spec_file_injection` for more file injection options.

Continuous File Sync with Rsync
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Upload files continuously to a running task as they change on your local machine:

.. code-block:: bash

   $ osmo workflow submit training.yaml --rsync ./code:/workspace

   Workflow submit successful.
   Workflow ID        - training-1
   Workflow Overview  - https://osmo.example.com/workflows/training-1

   Rsync daemon started in detached process: PID 12345
   To view daemon logs: tail -f ~/.local/state/osmo/rsync/rsync_daemon_training-1_train.log

This is perfect for:

* **Active development** - Edit code locally and have it instantly available in your running task
* **Iterative debugging** - Update scripts without resubmitting the workflow
* **Live data feeds** - Stream data files to long-running jobs

.. seealso::

   See :ref:`workflow_interactive_rsync` for detailed rsync usage and options.

Advanced CLI Options
--------------------

Parameterize Workflows
~~~~~~~~~~~~~~~~~~~~~~

Override workflow values at submission time:

.. code-block:: bash

   $ osmo workflow submit train.yaml \
       --set learning_rate=0.001 \
       --set batch_size=32 \
       --set-string model_name="bert-base" \
       --set-env WANDB_PROJECT=my-experiment

Set Workflow Labels
~~~~~~~~~~~~~~~~~~~

Add or override immutable workflow labels with repeatable ``--label key=value``
flags. A command-line value wins over the same key in the workflow YAML.

.. code-block:: bash

   $ osmo workflow submit training.yaml \
       --label team=robotics \
       --label experiment=run42

Immediately after ``--label``, a token in ``KEY=VALUE`` form is treated as the
label assignment even if it starts with a hyphen or resembles a command option.
Label keys must start with a letter or number, so both ``--label -key=val`` and
``--label=-key=val`` reach label validation and are rejected with an error
identifying ``-key`` as invalid.

For example, ``--label --pool=foo`` is rejected as an invalid label key
``--pool``, while ``--label --pool foo`` reports a missing label argument.
Use ``--label team=alpha --pool=foo`` to set both a label and a pool.
The ``--`` argument terminator retains its usual meaning.

The same flag and validation behavior apply to app submission
(``osmo app submit <app-name>``) and resubmission by workflow ID
(``osmo workflow submit <workflow-id>``). Restart does not accept label
overrides because it reuses the stored specification; resubmit the workflow
when a stored label must change.

Validate labels and any administrator policy without creating a workflow:

.. code-block:: bash

   $ osmo workflow validate training.yaml --label team=robotics

If a label policy is in warn mode, the submission succeeds but prints a
``WARNING:`` line explaining what to change before the policy is enforced,
for example::

   WARNING: Workflow is missing label 'team'; add it now to avoid rejected
   submissions once it is required.

In enforce mode the submission is rejected and the error identifies the
missing key or disallowed value.

Find workflows with an exact label, a glob selector, an alternative selector,
or a missing key:

.. code-block:: bash

   $ osmo workflow list --label team=robotics --label experiment=run42
   $ osmo workflow list --label 'project=robotics_*'
   $ osmo workflow list --label 'project=(sim_*|hil_*)'
   $ osmo workflow list --label 'team=robotics_(a|b)'
   $ osmo workflow list --no-label team

Label selectors are case-sensitive. ``*`` matches zero or more characters;
every other character, including ``_``, is literal. A parenthesized ``|`` group
matches any one of its alternatives, which can themselves contain ``*``. Groups
cannot nest, each needs at least two alternatives, and one selector can expand
to at most 32 combinations. Quote selectors so the shell does not interpret
them.

Repeated ``--label`` filters combine with AND; alternatives within one selector
combine with OR. Pattern syntax applies only to list filters: submission and
validation still require exact Kubernetes label values.

Dry Run Validation
~~~~~~~~~~~~~~~~~~

Validate your workflow without actually submitting it:

.. code-block:: bash

   $ osmo workflow submit training.yaml --dry-run
   # Prints the rendered workflow specification without submitting

Target Specific Pools
~~~~~~~~~~~~~~~~~~~~~

Submit to a specific compute pool:

.. code-block:: bash

   $ osmo workflow submit training.yaml --pool gpu-pool-a100

Set Priority
~~~~~~~~~~~~

Control scheduling priority:

.. code-block:: bash

   $ osmo workflow submit training.yaml --priority HIGH
   # Options: HIGH, NORMAL, LOW

.. seealso::

   For complete CLI reference, see :ref:`cli_reference_workflow_submit`.
