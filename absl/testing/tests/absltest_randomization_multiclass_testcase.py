# Copyright 2026 The Abseil Authors.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Multi-class stub tests for absltest_randomization_test.py."""

import sys

from absl.testing import absltest


class _RecordingBase(absltest.TestCase):

  @classmethod
  def setUpClass(cls):
    super().setUpClass()
    sys.stderr.write(f'\nevent setUpClass {cls.__name__}\n')

  @classmethod
  def tearDownClass(cls):
    sys.stderr.write(f'\nevent tearDownClass {cls.__name__}\n')
    super().tearDownClass()


class ClassA(_RecordingBase):

  def test_1(self):
    sys.stderr.write('\nevent test ClassA test_1\n')

  def test_2(self):
    sys.stderr.write('\nevent test ClassA test_2\n')

  def test_3(self):
    sys.stderr.write('\nevent test ClassA test_3\n')


class ClassB(_RecordingBase):

  def test_1(self):
    sys.stderr.write('\nevent test ClassB test_1\n')

  def test_2(self):
    sys.stderr.write('\nevent test ClassB test_2\n')

  def test_3(self):
    sys.stderr.write('\nevent test ClassB test_3\n')


class ClassC(_RecordingBase):

  def test_1(self):
    sys.stderr.write('\nevent test ClassC test_1\n')

  def test_2(self):
    sys.stderr.write('\nevent test ClassC test_2\n')

  def test_3(self):
    sys.stderr.write('\nevent test ClassC test_3\n')


if __name__ == '__main__':
  absltest.main()
