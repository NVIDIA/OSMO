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

.. _workflow_interactive_port_forward:

============
Port-Forward
============

Forward a port from a running task to access its service on your computer.

CLI
===

Forward ports from a running task of your workflow to your local host or browser using ``port-forward`` command.
For detailed CLI options, see :ref:`osmo workflow port-forward <cli_reference_workflow_port_forward>`.

If your workflow is hosting a **web application** that listens on a **single** port, you can go to the URL provided after running port forwarding to view
the application through your web browser. If your workflow is hosting a more complex service like Isaac Sim, you can
need to use the a corresponding local client to access the service.

.. dropdown:: Example
    :color: primary
    :icon: command-palette
    :open:

    .. code-block:: bash

        $ osmo workflow port-forward wf-1 webserver --port 9000:9000
        Starting port forwarding from wf-1/webserver to 9000. Please visit http://localhost:9000 if a web application is hosted by the task.

    To stop the port forwarding, simply hit :kbd:`Ctrl+C` in the port-forwarding terminal.


Browser
=======

Forwarding a port through the browser is useful when your task has a web service running that
listens on a single port and serves http traffic, such as a
`Jupyter Notebook <https://github.com/NVIDIA/OSMO/tree/main/cookbook/integration_and_tools/jupyterlab>`_,
a `VSCode Server <https://github.com/NVIDIA/OSMO/tree/main/cookbook/integration_and_tools/vscode>`_
or a `Ray dashboard <https://github.com/NVIDIA/OSMO/tree/main/cookbook/integration_and_tools/ray>`_ .

Open the workflow and select the task that hosts the web service.
Check that its status is **Running** and note the workflow and task names in the panel.

.. image:: task_shell.png
  :width: 100%
  :alt: Selected running task with the workflow and task names above the status

Use those names in the CLI command above, with the port that the service listens on.
Open the local URL printed by the command in your browser. Keep the command running
while you use the service.
