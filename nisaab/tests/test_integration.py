import json,unittest
from pathlib import Path
import numpy as np
from nisaab import analyse_wealth_statement
from nisaab.numpy_cnn import initialize,gradients,forward,softmax
from nisaab.classifier import encode
from tests.test_core import tx
class Integration(unittest.TestCase):
    def test_example(self):
        args=json.loads((Path(__file__).resolve().parents[1]/'examples/input.json').read_text())
        result=analyse_wealth_statement(**args)
        self.assertEqual(result['reconciliation']['gap'],-5000)
        self.assertEqual(result['withholding']['claimable'],150)
        self.assertEqual(result['gap_explanations']['alternatives'][0]['items'][0]['effect'],-5000)
    def test_model_gradient(self):
        w=initialize(27)
        x,n=encode([tx('a',100,n='BANK WHT')])
        y=np.array([12])
        g=gradients(w,x,n,y)
        def loss(): return -np.log(softmax(forward(w,x,n)[0])[0,y[0]])
        for k in ('embedding','kernel','head','bias','out_bias'):
            idx=np.unravel_index(np.argmax(np.abs(g[k])),g[k].shape)
            orig=w[k][idx]
            w[k][idx]=orig+.001
            a=loss()
            w[k][idx]=orig-.001
            b=loss()
            w[k][idx]=orig
            self.assertAlmostEqual(float((a-b)/.002),float(g[k][idx]),delta=.002)
