# Copyright 2017 The Abseil Authors.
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

"""Tests for test randomization."""

import io
import itertools
import random
import subprocess
import sys
import types
import unittest

from absl import flags
from absl.testing import _bazelize_command
from absl.testing import absltest
from absl.testing import flagsaver
from absl.testing import parameterized
from absl.testing.tests import absltest_env

FLAGS = flags.FLAGS


class TestOrderRandomizationTest(parameterized.TestCase):
  """Integration tests: Runs a py_test binary with randomization.

  This is done by setting flags and environment variables.
  """

  def setUp(self):
    super().setUp()
    self._test_name = 'absl/testing/tests/absltest_randomization_testcase'

  def _run_test(self, extra_argv, extra_env):
    """Runs the py_test binary in a subprocess, with the given args or env.

    Args:
      extra_argv: extra args to pass to the test
      extra_env: extra env vars to set when running the test

    Returns:
      (stdout, test_cases, exit_code) tuple of (str, list of strs, int).
    """
    env = absltest_env.inherited_env()
    # If *this* test is being run with this flag, we don't want to
    # automatically set it for all tests we run.
    env.pop('TEST_RANDOMIZE_ORDERING_SEED', '')
    if extra_env is not None:
      env.update(extra_env)

    command = [
        _bazelize_command.get_executable_path(self._test_name)
    ] + extra_argv
    proc = subprocess.Popen(
        args=command,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    stdout, _ = proc.communicate()

    test_lines = [l for l in stdout.splitlines() if l.startswith('class ')]
    return stdout, test_lines, proc.wait()

  def test_no_args(self):
    output, tests, exit_code = self._run_test([], None)
    self.assertEqual(0, exit_code, msg='command output: ' + output)
    self.assertNotIn('Randomizing test order with seed:', output)
    cases = ['class A test ' + t for t in ('A', 'B', 'C')]
    self.assertEqual(cases, tests)

  @parameterized.parameters(
      {
          'argv': ['--test_randomize_ordering_seed=random'],
          'env': None,
      },
      {
          'argv': [],
          'env': {
              'TEST_RANDOMIZE_ORDERING_SEED': 'random',
          },
      },
  )
  def test_simple_randomization(self, argv, env):
    output, tests, exit_code = self._run_test(argv, env)
    self.assertEqual(0, exit_code, msg='command output: ' + output)
    self.assertIn('Randomizing test order with seed: ', output)
    cases = ['class A test ' + t for t in ('A', 'B', 'C')]
    # This may come back in any order; we just know it'll be the same
    # set of elements.
    self.assertSameElements(cases, tests)

  @parameterized.parameters(
      {
          'argv': ['--test_randomize_ordering_seed=1'],
          'env': None,
      },
      {
          'argv': [],
          'env': {'TEST_RANDOMIZE_ORDERING_SEED': '1'},
      },
      {
          'argv': [],
          'env': {'LATE_SET_TEST_RANDOMIZE_ORDERING_SEED': '1'},
      },
  )
  def test_fixed_seed(self, argv, env):
    output, tests, exit_code = self._run_test(argv, env)
    self.assertEqual(0, exit_code, msg='command output: ' + output)
    self.assertIn('Randomizing test order with seed: 1', output)
    # Even though we know the seed, we need to shuffle the tests here, since
    # this behaves differently in Python2 vs Python3.
    shuffled_cases = ['A', 'B', 'C']
    random.Random(1).shuffle(shuffled_cases)
    cases = ['class A test ' + t for t in shuffled_cases]
    # We know what order this will come back for the random seed we've
    # specified.
    self.assertEqual(cases, tests)

  @parameterized.parameters(
      {
          'argv': ['--test_randomize_ordering_seed=0'],
          'env': {'TEST_RANDOMIZE_ORDERING_SEED': 'random'},
      },
      {
          'argv': [],
          'env': {'TEST_RANDOMIZE_ORDERING_SEED': '0'},
      },
  )
  def test_disabling_randomization(self, argv, env):
    output, tests, exit_code = self._run_test(argv, env)
    self.assertEqual(0, exit_code, msg='command output: ' + output)
    self.assertNotIn('Randomizing test order with seed:', output)
    cases = ['class A test ' + t for t in ('A', 'B', 'C')]
    self.assertEqual(cases, tests)


class MultiClassTestOrderRandomizationTest(parameterized.TestCase):
  """Tests for cross-TestCase-class ordering randomization."""

  def setUp(self):
    super().setUp()
    self._multiclass_test_name = (
        'absl/testing/tests/absltest_randomization_multiclass_testcase'
    )

  def _run_multiclass_test(self, extra_argv, extra_env=None):
    env = absltest_env.inherited_env()
    env.pop('TEST_RANDOMIZE_ORDERING_SEED', '')
    env.pop('TESTBRIDGE_TEST_ONLY', '')
    if extra_env is not None:
      env.update(extra_env)

    command = [
        _bazelize_command.get_executable_path(self._multiclass_test_name)
    ] + extra_argv
    proc = subprocess.Popen(
        args=command,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    stdout, _ = proc.communicate()
    events = [
        line.removeprefix('event ')
        for line in stdout.splitlines()
        if line.startswith('event ')
    ]
    return stdout, events, proc.wait()

  def _assert_valid_class_grouping(self, events, expected_classes):
    """Verifies setUpClass/tearDownClass run once per class around its tests."""
    seen_classes = []
    active_class = None
    finished_classes: set[str] = set()
    executed_tests = []
    for event in events:
      parts = event.split()
      kind, cls_name = parts[0], parts[1]
      if kind == 'setUpClass':
        self.assertIsNone(active_class)
        self.assertNotIn(cls_name, finished_classes)
        active_class = cls_name
        seen_classes.append(cls_name)
      elif kind == 'test':
        self.assertEqual(active_class, cls_name)
        executed_tests.append((cls_name, parts[2]))
      elif kind == 'tearDownClass':
        self.assertEqual(active_class, cls_name)
        finished_classes.add(cls_name)
        active_class = None
      else:
        self.fail(f'Unexpected event: {event}')
    self.assertIsNone(active_class)
    self.assertCountEqual(expected_classes, seen_classes)
    return seen_classes, executed_tests

  @parameterized.parameters(
      {'argv': [], 'env': None},
      {'argv': ['--test_randomize_ordering_seed=0'], 'env': None},
      {'argv': [], 'env': {'TEST_RANDOMIZE_ORDERING_SEED': '0'}},
  )
  def test_default_and_zero_seed_preserve_order(self, argv, env):
    output, events, exit_code = self._run_multiclass_test(argv, env)
    self.assertEqual(0, exit_code, msg='command output: ' + output)
    self.assertNotIn('Randomizing test order with seed:', output)
    class_order, executed_tests = self._assert_valid_class_grouping(
        events, ['ClassA', 'ClassB', 'ClassC']
    )
    self.assertEqual(['ClassA', 'ClassB', 'ClassC'], class_order)
    expected_tests = list(
        itertools.product(
            ('ClassA', 'ClassB', 'ClassC'),
            ('test_1', 'test_2', 'test_3'),
        )
    )
    self.assertEqual(expected_tests, executed_tests)

  def test_cross_class_order_varies_across_seeds(self):
    expected_all_tests = list(
        itertools.product(
            ('ClassA', 'ClassB', 'ClassC'),
            ('test_1', 'test_2', 'test_3'),
        )
    )
    observed_class_orders = set()
    for seed in ('1', '2', '3', '4', '5', '6'):
      output, events, exit_code = self._run_multiclass_test(
          [f'--test_randomize_ordering_seed={seed}']
      )
      self.assertEqual(0, exit_code, msg='command output: ' + output)
      self.assertEqual(1, output.count('Randomizing test order with seed:'))
      class_order, executed_tests = self._assert_valid_class_grouping(
          events, ['ClassA', 'ClassB', 'ClassC']
      )
      self.assertCountEqual(expected_all_tests, executed_tests)
      observed_class_orders.add(tuple(class_order))

    self.assertGreater(len(observed_class_orders), 1)
    self.assertNotEqual({('ClassA', 'ClassB', 'ClassC')}, observed_class_orders)

  def test_fixed_seed_deterministic_across_runs(self):
    output1, events1, code1 = self._run_multiclass_test(
        ['--test_randomize_ordering_seed=42']
    )
    output2, events2, code2 = self._run_multiclass_test(
        [], {'TEST_RANDOMIZE_ORDERING_SEED': '42'}
    )
    self.assertEqual(0, code1, msg=output1)
    self.assertEqual(0, code2, msg=output2)
    self.assertEqual(1, output1.count('Randomizing test order with seed:'))
    self.assertEqual(1, output2.count('Randomizing test order with seed:'))
    self._assert_valid_class_grouping(events1, ['ClassA', 'ClassB', 'ClassC'])
    self.assertEqual(events1, events2)

  def test_filtering_with_randomization_is_deterministic(self):
    observed_orders = set()
    for seed in ('1', '2', '3', '4', '5', '6'):
      output1, events1, code1 = self._run_multiclass_test(
          [f'--test_randomize_ordering_seed={seed}'],
          {'TESTBRIDGE_TEST_ONLY': 'test_1'},
      )
      output2, events2, code2 = self._run_multiclass_test(
          [f'--test_randomize_ordering_seed={seed}'],
          {'TESTBRIDGE_TEST_ONLY': 'test_1'},
      )
      self.assertEqual(0, code1, msg=output1)
      self.assertEqual(0, code2, msg=output2)
      self.assertEqual(events1, events2)
      class_order, executed_tests = self._assert_valid_class_grouping(
          events1, ['ClassA', 'ClassB', 'ClassC']
      )
      self.assertCountEqual(
          [('ClassA', 'test_1'), ('ClassB', 'test_1'), ('ClassC', 'test_1')],
          executed_tests,
      )
      observed_orders.add(tuple(class_order))

    self.assertGreater(len(observed_orders), 1)

  def _make_recording_classes_module(self, log):
    class ClassA(absltest.TestCase):

      @classmethod
      def setUpClass(cls):
        super().setUpClass()
        log.append(('setUpClass', 'ClassA'))

      @classmethod
      def tearDownClass(cls):
        log.append(('tearDownClass', 'ClassA'))
        super().tearDownClass()

      def test_1(self):
        log.append(('test', 'ClassA', 'test_1'))

      def test_2(self):
        log.append(('test', 'ClassA', 'test_2'))

    class ClassB(absltest.TestCase):

      @classmethod
      def setUpClass(cls):
        super().setUpClass()
        log.append(('setUpClass', 'ClassB'))

      @classmethod
      def tearDownClass(cls):
        log.append(('tearDownClass', 'ClassB'))
        super().tearDownClass()

      def test_1(self):
        log.append(('test', 'ClassB', 'test_1'))

    module = types.ModuleType('fake_recording_module')
    setattr(module, 'ClassA', ClassA)
    setattr(module, 'ClassB', ClassB)
    return module, ClassA, ClassB

  def _assert_grouped_randomization(self, log, load_suite):
    expected_tests = {
        ('ClassA', 'test_1'),
        ('ClassA', 'test_2'),
        ('ClassB', 'test_1'),
    }
    seen_class_orders = set()
    for seed in ('1', '2', '3', '4', '5'):
      log.clear()
      with flagsaver.as_parsed((absltest.TEST_RANDOMIZE_ORDERING_SEED, seed)):
        suite = load_suite(absltest.TestLoader())
      result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
      self.assertTrue(
          result.wasSuccessful(), msg=result.errors + result.failures
      )
      setup_classes = [entry[1] for entry in log if entry[0] == 'setUpClass']
      teardown_classes = [
          entry[1] for entry in log if entry[0] == 'tearDownClass'
      ]
      executed_tests = [
          (entry[1], entry[2]) for entry in log if entry[0] == 'test'
      ]
      self.assertCountEqual(['ClassA', 'ClassB'], setup_classes)
      self.assertEqual(setup_classes, teardown_classes)
      self.assertCountEqual(expected_tests, executed_tests)
      seen_class_orders.add(tuple(setup_classes))

    self.assertEqual(
        {('ClassA', 'ClassB'), ('ClassB', 'ClassA')}, seen_class_orders
    )

  def test_load_tests_from_names_groups_by_class_and_randomizes(self):
    log: list[tuple[str, ...]] = []
    module, _, _ = self._make_recording_classes_module(log)
    names = ['ClassA.test_1', 'ClassB.test_1', 'ClassA.test_2']

    with flagsaver.as_parsed((absltest.TEST_RANDOMIZE_ORDERING_SEED, '0')):
      default_suite = absltest.TestLoader().loadTestsFromNames(
          names, module=module
      )
    result = unittest.TextTestRunner(stream=io.StringIO()).run(default_suite)
    self.assertTrue(result.wasSuccessful())
    self.assertEqual(
        [
            ('setUpClass', 'ClassA'),
            ('test', 'ClassA', 'test_1'),
            ('tearDownClass', 'ClassA'),
            ('setUpClass', 'ClassB'),
            ('test', 'ClassB', 'test_1'),
            ('tearDownClass', 'ClassB'),
            ('setUpClass', 'ClassA'),
            ('test', 'ClassA', 'test_2'),
            ('tearDownClass', 'ClassA'),
        ],
        log,
    )

    self._assert_grouped_randomization(
        log, lambda loader: loader.loadTestsFromNames(names, module=module)
    )

  def test_load_tests_from_names_single_class_split_group_randomizes(self):
    log: list[tuple[str, ...]] = []

    class ClassA(absltest.TestCase):

      @classmethod
      def setUpClass(cls):
        super().setUpClass()
        log.append(('setUpClass', 'ClassA'))

      @classmethod
      def tearDownClass(cls):
        log.append(('tearDownClass', 'ClassA'))
        super().tearDownClass()

      def test_1(self):
        log.append(('test', 'ClassA', 'test_1'))

      def test_2(self):
        log.append(('test', 'ClassA', 'test_2'))

      def test_3(self):
        log.append(('test', 'ClassA', 'test_3'))

    module = types.ModuleType('fake_single_class_module')
    setattr(module, 'ClassA', ClassA)
    names = ['ClassA.test_1', 'ClassA.test_2', 'ClassA.test_3']

    observed_orders = set()
    for seed in ('1', '2', '3', '4', '5', '6'):
      log.clear()
      with flagsaver.as_parsed((absltest.TEST_RANDOMIZE_ORDERING_SEED, seed)):
        suite = absltest.TestLoader().loadTestsFromNames(names, module=module)
      result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
      self.assertTrue(
          result.wasSuccessful(), msg=result.errors + result.failures
      )
      setup_classes = [entry[1] for entry in log if entry[0] == 'setUpClass']
      teardown_classes = [
          entry[1] for entry in log if entry[0] == 'tearDownClass'
      ]
      executed_tests = [entry[2] for entry in log if entry[0] == 'test']
      self.assertEqual(['ClassA'], setup_classes)
      self.assertEqual(['ClassA'], teardown_classes)
      self.assertCountEqual(['test_1', 'test_2', 'test_3'], executed_tests)
      observed_orders.add(tuple(executed_tests))

    self.assertGreater(len(observed_orders), 1)

  def test_load_tests_from_names_preserves_module_fixtures_across_modules(self):
    log: list[tuple[str, ...]] = []
    mod1_name = '_absltest_fake_mod_1'
    mod2_name = '_absltest_fake_mod_2'
    mod1 = types.ModuleType(mod1_name)
    mod2 = types.ModuleType(mod2_name)

    def make_recording_class(cls_name, mod_name, test_names):
      class _RecordingTest(absltest.TestCase):

        @classmethod
        def setUpClass(cls):
          super().setUpClass()
          log.append(('setUpClass', cls_name))

        @classmethod
        def tearDownClass(cls):
          log.append(('tearDownClass', cls_name))
          super().tearDownClass()

      _RecordingTest.__name__ = cls_name
      _RecordingTest.__qualname__ = cls_name
      _RecordingTest.__module__ = mod_name
      for test_name in test_names:

        def _test_fn(self, method_name=test_name):
          del self
          log.append(('test', mod_name, cls_name, method_name))

        setattr(_RecordingTest, test_name, _test_fn)
      return _RecordingTest

    setattr(mod1, 'setUpModule', lambda: log.append(('setUpModule', mod1_name)))
    setattr(
        mod1,
        'tearDownModule',
        lambda: log.append(('tearDownModule', mod1_name)),
    )
    setattr(mod2, 'setUpModule', lambda: log.append(('setUpModule', mod2_name)))
    setattr(
        mod2,
        'tearDownModule',
        lambda: log.append(('tearDownModule', mod2_name)),
    )

    mod1_a = make_recording_class('Mod1ClassA', mod1_name, ('test_1', 'test_2'))
    mod1_b = make_recording_class('Mod1ClassB', mod1_name, ('test_1',))
    mod2_c = make_recording_class('Mod2ClassC', mod2_name, ('test_1',))
    setattr(mod1, 'Mod1ClassA', mod1_a)
    setattr(mod1, 'Mod1ClassB', mod1_b)
    setattr(mod2, 'Mod2ClassC', mod2_c)

    sys.modules[mod1_name] = mod1
    sys.modules[mod2_name] = mod2
    self.addCleanup(sys.modules.pop, mod1_name, None)
    self.addCleanup(sys.modules.pop, mod2_name, None)

    names = [
        f'{mod1_name}.Mod1ClassA.test_1',
        f'{mod2_name}.Mod2ClassC.test_1',
        f'{mod1_name}.Mod1ClassB.test_1',
        f'{mod1_name}.Mod1ClassA.test_2',
    ]
    seen_module_orders = set()
    seen_mod1_class_orders = set()
    for seed in ('1', '2', '3', '4', '5', '6'):
      log.clear()
      with flagsaver.as_parsed((absltest.TEST_RANDOMIZE_ORDERING_SEED, seed)):
        suite = absltest.TestLoader().loadTestsFromNames(names)
      result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
      self.assertTrue(
          result.wasSuccessful(), msg=result.errors + result.failures
      )

      setup_modules = [e[1] for e in log if e[0] == 'setUpModule']
      teardown_modules = [e[1] for e in log if e[0] == 'tearDownModule']
      self.assertCountEqual([mod1_name, mod2_name], setup_modules)
      self.assertEqual(setup_modules, teardown_modules)
      seen_module_orders.add(tuple(setup_modules))

      active_mod = None
      finished_mods: set[str] = set()
      mod1_classes: list[str] = []
      for entry in log:
        if entry[0] == 'setUpModule':
          self.assertIsNone(active_mod)
          self.assertNotIn(entry[1], finished_mods)
          active_mod = entry[1]
        elif entry[0] == 'tearDownModule':
          self.assertEqual(active_mod, entry[1])
          finished_mods.add(entry[1])
          active_mod = None
        elif entry[0] == 'test':
          self.assertEqual(active_mod, entry[1])
          if entry[1] == mod1_name and entry[2] not in mod1_classes:
            mod1_classes.append(entry[2])
      self.assertIsNone(active_mod)
      seen_mod1_class_orders.add(tuple(mod1_classes))

      setup_classes = [e[1] for e in log if e[0] == 'setUpClass']
      teardown_classes = [e[1] for e in log if e[0] == 'tearDownClass']
      self.assertCountEqual(
          ['Mod1ClassA', 'Mod1ClassB', 'Mod2ClassC'], setup_classes
      )
      self.assertEqual(setup_classes, teardown_classes)

    self.assertEqual(
        {(mod1_name, mod2_name), (mod2_name, mod1_name)},
        seen_module_orders,
    )
    self.assertEqual(
        {('Mod1ClassA', 'Mod1ClassB'), ('Mod1ClassB', 'Mod1ClassA')},
        seen_mod1_class_orders,
    )

  def test_flat_load_tests_suite_groups_by_class_and_randomizes(self):
    log: list[tuple[str, ...]] = []
    module, class_a, class_b = self._make_recording_classes_module(log)

    def load_tests(unused_loader, unused_tests, unused_pattern):
      return unittest.TestSuite([
          class_a('test_1'),
          class_b('test_1'),
          class_a('test_2'),
      ])

    setattr(module, 'load_tests', load_tests)
    self._assert_grouped_randomization(
        log, lambda loader: loader.loadTestsFromModule(module)
    )

  def test_custom_test_suite_subclass_is_preserved(self):
    log: list[tuple[str, ...]] = []
    module, class_a, class_b = self._make_recording_classes_module(log)

    class RecordingSuite(unittest.TestSuite):

      def run(self, result, debug=False):
        log.append(('custom_suite_run',))
        return super().run(result, debug=debug)

    def load_tests(unused_loader, unused_tests, unused_pattern):
      return unittest.TestSuite([
          RecordingSuite([class_a('test_1')]),
          class_b('test_1'),
          class_a('test_2'),
      ])

    setattr(module, 'load_tests', load_tests)
    observed_test_orders = set()
    for seed in ('1', '2', '3', '4', '5'):
      log.clear()
      with flagsaver.as_parsed((absltest.TEST_RANDOMIZE_ORDERING_SEED, seed)):
        suite = absltest.TestLoader().loadTestsFromModule(module)
      result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
      self.assertTrue(
          result.wasSuccessful(), msg=result.errors + result.failures
      )
      self.assertEqual(1, log.count(('custom_suite_run',)))
      executed_tests = [
          (entry[1], entry[2]) for entry in log if entry[0] == 'test'
      ]
      self.assertCountEqual(
          [('ClassA', 'test_1'), ('ClassA', 'test_2'), ('ClassB', 'test_1')],
          executed_tests,
      )
      observed_test_orders.add(tuple(executed_tests))

    self.assertGreater(len(observed_test_orders), 1)

  def test_discover_randomizes_module_order(self):
    temp_dir = self.create_tempdir()

    def cleanup_discovery():
      while temp_dir.full_path in sys.path:
        sys.path.remove(temp_dir.full_path)
      for mod_name in ('test_alpha', 'test_beta', 'test_gamma'):
        sys.modules.pop(mod_name, None)

    self.addCleanup(cleanup_discovery)
    temp_dir.create_file(
        'test_alpha.py',
        content=(
            'from absl.testing import absltest\n'
            'class AlphaTest(absltest.TestCase):\n'
            '  def test_a(self): pass\n'
        ),
    )
    temp_dir.create_file(
        'test_beta.py',
        content=(
            'from absl.testing import absltest\n'
            'class BetaTest(absltest.TestCase):\n'
            '  def test_b(self): pass\n'
        ),
    )
    temp_dir.create_file(
        'test_gamma.py',
        content=(
            'from absl.testing import absltest\n'
            'class GammaTest(absltest.TestCase):\n'
            '  def test_c(self): pass\n'
        ),
    )

    def collect_module_ids(root_suite):
      ids = []
      for mod_suite in root_suite:
        for cls_suite in mod_suite:
          for test in cls_suite:
            ids.append(test.id().split('.')[0])
      return ids

    with flagsaver.as_parsed((absltest.TEST_RANDOMIZE_ORDERING_SEED, '0')):
      default_suite = absltest.TestLoader().discover(temp_dir.full_path)
    default_ids = collect_module_ids(default_suite)
    self.assertEqual(['test_alpha', 'test_beta', 'test_gamma'], default_ids)

    observed_orders = set()
    for seed in ('1', '2', '3', '4', '5', '6'):
      with flagsaver.as_parsed((absltest.TEST_RANDOMIZE_ORDERING_SEED, seed)):
        suite = absltest.TestLoader().discover(temp_dir.full_path)
      ids = collect_module_ids(suite)
      self.assertCountEqual(['test_alpha', 'test_beta', 'test_gamma'], ids)
      observed_orders.add(tuple(ids))

    self.assertGreater(len(observed_orders), 1)


if __name__ == '__main__':
  absltest.main()
