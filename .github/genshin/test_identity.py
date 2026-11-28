import json
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]


class IdentityTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == 'win32', 'Windows native thread description regression')
    def test_native_description_exists_before_short_lived_target_runs(self):
        program = '''
import threading
from genshin_identity import install_identity, current_thread_description
install_identity()
descriptions = []
for _ in range(30):
    worker = threading.Thread(target=lambda: descriptions.append(current_thread_description()))
    worker.start()
    worker.join(10)
assert descriptions == ['Genshin'] * 30, descriptions
'''
        completed = subprocess.run([sys.executable, '-c', program], cwd=ROOT, text=True, capture_output=True, timeout=30)
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_main_and_worker_thread_names_and_native_descriptions(self):
        helper = ROOT / 'genshin_identity.py'
        self.assertTrue(helper.exists(), 'runtime identity helper is not implemented')
        program = '''
import json, threading
from genshin_identity import install_identity, current_thread_description
install_identity()
install_identity()
result = {'main': threading.current_thread().name, 'main_native': current_thread_description()}
ready = threading.Event()
release = threading.Event()
def work():
    ready.set()
    release.wait(10)
worker = threading.Thread(target=work, name='old-project-worker')
worker.start()
try:
    assert ready.wait(10)
    result['worker'] = worker.name
    from genshin_identity import thread_description
    result['worker_native'] = thread_description(worker.native_id)
finally:
    release.set()
    worker.join(10)
result['alive'] = worker.is_alive()
print(json.dumps(result))
'''
        completed = subprocess.run([sys.executable, '-c', program], cwd=ROOT, text=True, capture_output=True, check=True, timeout=30)
        result = json.loads(completed.stdout)
        self.assertEqual(result['main'], 'Genshin')
        self.assertEqual(result['worker'], 'Genshin')
        self.assertFalse(result['alive'])
        if sys.platform == 'win32':
            self.assertEqual(result['main_native'], 'Genshin')
            self.assertEqual(result['worker_native'], 'Genshin')

    def test_a_thread_subclass_keeps_its_run_behavior(self):
        self.assertTrue((ROOT / 'genshin_identity.py').exists(), 'runtime identity helper is not implemented')
        program = '''
import threading
from genshin_identity import install_identity
install_identity()
class Worker(threading.Thread):
    def run(self):
        self.result = 42
worker = Worker(name='project-specific-thread')
worker.start()
worker.join(10)
assert worker.result == 42
assert worker.name == 'Genshin'
'''
        subprocess.run([sys.executable, '-c', program], cwd=ROOT, text=True, capture_output=True, check=True, timeout=30)


if __name__ == '__main__':
    unittest.main(verbosity=2)
