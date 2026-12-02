"""Check the shipped graph with system ONNX Runtime, without Python bindings.

This short-lived verification process uses the stable OrtApi v1 function
table. It opens a trusted project graph and checks output shape and type
before exposing the result buffer to NumPy.
"""
import ctypes as C
import numpy as np
from nisaab.synth import person
from nisaab.classifier import encode
from nisaab.numpy_cnn import forward
from pathlib import Path
import json
P=C.c_void_p
I=C.c_int
S=C.c_size_t
B=C.c_char_p
class Base(C.Structure):
    _fields_=[('api',C.CFUNCTYPE(C.POINTER(P),C.c_uint32)),('version',C.CFUNCTYPE(B))]
ort=C.CDLL('libonnxruntime.so.1.21')
ort.OrtGetApiBase.restype=C.POINTER(Base)
base=ort.OrtGetApiBase().contents
api=base.api(1)
def call(index,types,*args):
    status=C.CFUNCTYPE(P,*types)(api[index])(*args)
    if status:
        msg=C.CFUNCTYPE(B,P)(api[2])(status)
        raise RuntimeError(msg.decode())
def make(index,types,*args):
    out=P()
    call(index,[*types,C.POINTER(P)],*args,C.byref(out))
    return out
def tensor(a,dtype,info):
    shape=(C.c_int64*a.ndim)(*a.shape)
    return make(49,[P,P,S,C.POINTER(C.c_int64),S,I],info,a.ctypes.data,a.nbytes,shape,a.ndim,dtype)
w=dict(np.load('models/classifier_numpy.npz'))
path=Path('models/classifier_numpy.onnx')
samples=(person('validation',5000).rows+person('validation',5001).rows)[:100]
x,n=encode(samples)
expected=forward(w,x,n)[0]
env=make(3,[I,B],3,b'nisaab')
opt=make(10,[])
sess=make(7,[P,B,P],env,bytes(path),opt)
info=make(69,[I,I],1,0)
def check_batch(x, n, expected):
    inputs=(P*2)(tensor(x,7,info),tensor(n,1,info))
    out=(P*1)()
    call(9,[P,P,C.POINTER(B),C.POINTER(P),S,C.POINTER(B),S,C.POINTER(P)],
         sess,None,(B*2)(b'chars',b'numeric'),inputs,2,(B*1)(b'logits'),1,out)
    # OrtApi v1: GetTensorTypeAndShape, GetTensorElementType,
    # GetDimensionsCount, GetDimensions, and GetTensorMutableData.
    meta=make(65,[P],out[0])
    dtype=I()
    call(60,[P,C.POINTER(I)],meta,C.byref(dtype))
    ndim=S()
    call(61,[P,C.POINTER(S)],meta,C.byref(ndim))
    if dtype.value != 1 or ndim.value != expected.ndim:
        raise ValueError("Unexpected logits type or rank")
    shape=(C.c_int64 * ndim.value)()
    call(62,[P,C.POINTER(C.c_int64),S],meta,shape,ndim.value)
    if tuple(shape) != expected.shape:
        raise ValueError(f"Unexpected logits dimensions: {tuple(shape)}")
    addr=make(51,[P],out[0])
    actual=np.ctypeslib.as_array(C.cast(addr,C.POINTER(C.c_float)),shape=tuple(shape))
    if not np.isfinite(actual).all():
        raise ValueError("Non-finite ONNX logits")
    np.testing.assert_allclose(actual,expected,atol=1e-5,rtol=1e-5)
    return float(np.abs(actual-expected).max())

batch_errors={str(size):check_batch(x[:size],n[:size],expected[:size]) for size in (1,7,len(x))}
result=dict(runtime=base.version().decode(),backend='NumPy vs ONNX Runtime',examples=len(x),
            max_abs_logit_difference=max(batch_errors.values()),batch_errors=batch_errors,
            onnx_bytes=path.stat().st_size)
print(result)
Path('portable_parity.json').write_text(json.dumps(result,indent=2))
