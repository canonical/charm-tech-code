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
"""Report what people changed in a release pull request.

The release workflows draft a changelog entry, a title and release notes, and
open a pull request for people to fix them up. What they fix is the best
evidence there is for what the tooling should do differently next time. This
collects it in one place: the notes as drafted against the notes as merged, the
changelog lines that were edited, what reviewers said, and the tests that
failed and then passed on the release branch.
"""
