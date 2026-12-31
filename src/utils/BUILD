# SPDX-FileCopyrightText: Copyright (c) 2025 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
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

load("//bzl:py.bzl", "osmo_py_binary", "osmo_py_library", "osmo_python_wrapper")
load("@osmo_python_deps//:requirements.bzl", "requirement")
load("@io_bazel_rules_go//go:def.bzl", "go_library")

################################################################
#                      Go Libraries                            #
################################################################

go_library(
    name = "utils",
    srcs = [
        "env.go",
    ],
    importpath = "go.corp.nvidia.com/osmo/utils",
    visibility = ["//visibility:public"],
    deps = [
        "@in_gopkg_yaml_v3//:go_default_library",
    ],
)

################################################################
#                    Python Libraries                          #
################################################################

osmo_py_library(
    name = "token_expiry",
    srcs = ["token_expiry.py"],
    visibility = ["//visibility:public"],
)

osmo_py_library(
    name = "bootstrap_lib",
    srcs = ["bootstrap.py"],
    deps = [requirement("kubernetes"), ":token_expiry"],
    visibility = ["//visibility:public"],
)

osmo_python_wrapper(
    name = "bootstrap_wrapper",
    bin_name = "osmo-bootstrap",
    main = None,
    module = "src.utils.bootstrap",
    runfiles_dir = "/src/service/core/service_binary.runfiles",
)

alias(
    name = "bootstrap_wrapper_public",
    actual = ":bootstrap_wrapper",
    visibility = ["//visibility:public"],
)

osmo_py_library(
    name = "static_config",
    srcs = [
        "static_config.py",
    ],
    deps = [
        requirement("pydantic"),
        requirement("pyyaml"),
    ],
    visibility = ["//visibility:public"],
)

osmo_py_library(
    name = "ssl_config",
    srcs = [
        "ssl_config.py",
    ],
    deps = [
        requirement("cryptography"),
        requirement("pydantic"),
    ],
    visibility = ["//visibility:public"],
)

osmo_py_library(
    name = "auth",
    srcs = ["auth.py"],
    deps = [
        requirement("cryptography"),
        requirement("pydantic"),
        requirement("pyjwt"),
        requirement("jwcrypto"),
        "//src/lib/utils:common",
        "//src/lib/utils:osmo_errors",
    ],
    visibility = ["//visibility:public"],
)

osmo_py_library(
    name = "notify",
    srcs = ["notify.py"],
    data = [
        "//src/utils/resources:email_notification.html",
        "//src/utils/resources:osmo_logo.png",
    ],
    deps = [
        "//src/lib/utils:jinja_sandbox",
        requirement("pydantic"),
        requirement("slack_sdk"),
    ],
    visibility = ["//visibility:public"],
)

osmo_py_library(
    name = "yaml",
    srcs = ["yaml.py"],
    deps = [
        requirement("pyyaml"),
    ],
    visibility = ["//visibility:public"],
)

osmo_py_library(
    name = "configmap_state",
    srcs = ["configmap_state.py"],
    visibility = ["//visibility:public"],
)

osmo_py_library(
    name = "ssl_init",
    srcs = ["ssl_init.py"],
    deps = [
        requirement("kubernetes"),
        requirement("truststore"),
    ],
    visibility = ["//visibility:public"],
)

osmo_py_library(
    name = "internal_tls_bootstrap_lib",
    srcs = ["internal_tls_bootstrap.py"],
    deps = [
        "//src/utils:bootstrap_lib",
        requirement("cryptography"),
        requirement("kubernetes"),
    ],
    visibility = ["//visibility:public"],
)

osmo_py_library(
    name = "identity_bootstrap_lib",
    srcs = ["identity_bootstrap.py"],
    deps = [
        ":token_expiry",
        "//src/utils:bootstrap_lib",
        requirement("bcrypt"),
        requirement("kubernetes"),
    ],
    visibility = ["//visibility:public"],
)

osmo_py_binary(
    name = "identity_bootstrap_binary",
    main = "identity_bootstrap.py",
    srcs = ["identity_bootstrap.py"],
    deps = [":identity_bootstrap_lib"],
)

osmo_python_wrapper(
    name = "identity_bootstrap_wrapper",
    bin_name = "identity-bootstrap",
    main = None,
    module = "src.utils.identity_bootstrap",
    runfiles_dir = "/src/service/core/service_binary.runfiles",
)

alias(
    name = "identity_bootstrap_wrapper_public",
    actual = ":identity_bootstrap_wrapper",
    visibility = ["//visibility:public"],
)

osmo_py_binary(
    name = "internal_tls_bootstrap_binary",
    main = "internal_tls_bootstrap.py",
    srcs = ["internal_tls_bootstrap.py"],
    deps = [":internal_tls_bootstrap_lib"],
)

osmo_python_wrapper(
    name = "internal_tls_bootstrap_wrapper",
    bin_name = "internal-tls-bootstrap",
    main = None,
    module = "src.utils.internal_tls_bootstrap",
    runfiles_dir = "/src/service/core/service_binary.runfiles",
)

alias(
    name = "internal_tls_bootstrap_wrapper_public",
    actual = ":internal_tls_bootstrap_wrapper",
    visibility = ["//visibility:public"],
)

osmo_py_library(
    name = "backend_messages",
    srcs = ["backend_messages.py"],
    deps = [
        requirement("pydantic"),
        "//src/lib/utils:common",
        "//src/lib/utils:osmo_errors",
        "//src/utils/job:jobs_base",
    ],
    visibility = ["//visibility:public"],
)
