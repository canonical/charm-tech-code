# Copyright 2026 Canonical Ltd.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.


"""Check the Markdown and reST lines a change adds against the Charm Tech docs style.

The style is a small set of Vale rules (`styles/`), three of them at error
level: Latin abbreviations, product-name capitalisation, and link text that
is only a pointer. `docs-lint` runs Vale on the changed files and keeps only
the alerts on lines the diff adds, so a repository's existing docs do not
have to be cleaned up before the check can run. The `docs-lint` console
script (`_cli`) is the package's one I/O boundary: it runs git and Vale.
The diff parsing (`_diff`) and the filtering and reporting (`_report`) are
text in, text out.
"""
