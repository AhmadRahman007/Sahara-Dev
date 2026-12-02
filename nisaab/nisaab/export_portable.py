"""Export NumPy CNN parameters using a minimal ONNX protobuf writer (opset 12).

Only length-delimited fields and nonnegative varints are needed by this graph.
The regular PyTorch workflow instead calls torch.onnx.export.
"""
from pathlib import Path
import numpy as np

def varint(value:int)->bytes:
    parts=bytearray()
    while value>=128:
        parts.append((value&127)|128)
        value>>=7
    parts.append(value)
    return bytes(parts)

def field(tag:int,value:int|str|bytes)->bytes:
    if isinstance(value,int):
        return varint(tag<<3)+varint(value)
    data=value.encode() if isinstance(value,str) else value
    return varint((tag<<3)|2)+varint(len(data))+data

def attribute(name:str,value:int|list[int])->bytes:
    if isinstance(value,int):
        return field(1,name)+field(3,value)+field(20,2)
    return field(1,name)+b''.join(field(8,v) for v in value)+field(20,7)

def node(op,inputs,output,**attrs):
    return field(1,b''.join(field(1,v) for v in inputs)+field(2,output)+field(4,op)
                 +b''.join(field(5,attribute(k,v)) for k,v in attrs.items()))

def initializer(name,array):
    arr=np.asarray(array,dtype='<f4')
    tensor=b''.join(field(1,v) for v in arr.shape)+field(2,1)+field(8,name)+field(9,arr.tobytes())
    return field(5,tensor)

def value_info(tag,name,dtype,width):
    shape=field(1,field(2,'batch'))+field(1,field(1,width))
    return field(tag,field(1,name)+field(2,field(1,field(1,dtype)+field(2,shape))))

def export(weights:dict,path:Path):
    graph=b''.join([
        node('Gather',['embedding','chars'],'sequence',axis=0),
        node('Transpose',['sequence'],'channels',perm=[0,2,1]),
        node('Conv',['channels','kernel','bias'],'activations'),
        node('Relu',['activations'],'positive'),
        node('ReduceMax',['positive'],'pooled',axes=[2],keepdims=0),
        node('Concat',['pooled','numeric'],'features',axis=1),
        node('MatMul',['features','head'],'scores'),
        node('Add',['scores','out_bias'],'logits'),field(2,'Nisaab'),
        *(initializer(k,v.transpose(2,1,0) if k=='kernel' else v) for k,v in weights.items()),
        value_info(11,'chars',7,96),value_info(11,'numeric',1,5),value_info(12,'logits',1,len(weights['out_bias']))])
    path.write_bytes(field(1,7)+field(2,'nisaab')+field(7,graph)+field(8,field(2,12)))
