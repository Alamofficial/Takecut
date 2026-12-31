"""Use backend/voice/python.exe to run these offline checks."""
import os, sys, tempfile
from pathlib import Path
from unittest.mock import patch
import unittest
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'backend'))
import speech_batches as sb


class TestSpeechBatches(unittest.TestCase):
    def test_source_times(self):
        x = np.arange(20*16000, dtype='f')
        pack, = sb.plan([(0,1), (15,16)])
        audio = sb.samples(x, pack)
        self.assertEqual(len(audio), 36000)
        np.testing.assert_equal(audio[20000:], x[240000:256000])
        rows = sb.unpack(pack, [('yes',0,.5,.8),('hi',1.3,2.35,.9)])
        self.assertEqual(rows[1][0]['start'], .05)
        self.assertEqual(rows[1][0]['end'], 1)
        self.assertEqual(len(list(sb.plan([(0,1), (15,16)], True))), 2)
        self.assertEqual(len(list(sb.plan([(0,32),(32.5,34)]))), 2)

    def test_retry_and_cache(self):
        x = np.arange(38*16000, dtype='f')
        cfg = dict(recognizer='large',segments=[(0,16),(18,36)])
        calls = []
        def fake(model, group, options, precise):
            calls.append(len(group))
            if len(group)>1:
                raise RuntimeError('out of memory')
            return [[[dict(word='hello',start=0,end=.7,conf=.98)]]]
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ,LOCALAPPDATA=td), \
                patch.object(sb,'decode_batch',fake), patch.object(sb,'low_ram',lambda:False):
            def run():
                return sb.run(cfg, x, Path(td), lambda d:d, lambda **kw:None)
            first = run()
            self.assertEqual(calls,[2,1,1])
            if os.name=='nt':
                self.assertEqual(first,run())
                self.assertEqual(calls,[2,1,1])
                self.assertNotIn(b'hello', next(Path(td).rglob('*.tcw')).read_bytes())
                x[0] += 1
                run()
                self.assertEqual(calls,[2,1,1,1])
                cfg['hints']='new name'
                run()
                self.assertEqual(calls[-3:],[2,1,1])

if __name__=='__main__':
    unittest.main()
