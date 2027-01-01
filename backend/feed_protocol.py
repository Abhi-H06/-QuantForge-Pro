"""Minimal V3 LTPC wire schema. Matches the documented protobuf field numbers.
Unknown protobuf fields (full depth, auction extensions etc.) are ignored.
https://upstox.com/developer/api-documentation/v3/get-market-data-feed/
"""
import json, uuid
from google.protobuf import descriptor_pb2 as dp, descriptor_pool, message_factory
from google.protobuf.json_format import MessageToDict

F=dp.FieldDescriptorProto
p=dp.FileDescriptorProto(name='quantforge_ltpc_v3.proto',package='quantforge.feed',syntax='proto3')

def enum(name,values):
    e=p.enum_type.add(name=name)
    for i,v in enumerate(values): e.value.add(name=v,number=i)

def msg(name):return p.message_type.add(name=name)
def field(m,name,num,kind,type_name=None,repeated=False):
    f=m.field.add(name=name,number=num,type=kind,label=F.LABEL_REPEATED if repeated else F.LABEL_OPTIONAL)
    if type_name:f.type_name=type_name
    return f

def mapfield(m,name,num,valuekind,valuetype):
    entry=m.nested_type.add(name=name[0].upper()+name[1:]+'Entry');entry.options.map_entry=True
    field(entry,'key',1,F.TYPE_STRING);field(entry,'value',2,valuekind,valuetype)
    field(m,name,num,F.TYPE_MESSAGE,'.quantforge.feed.'+m.name+'.'+entry.name,True)

enum('Type',['initial_feed','live_feed','market_info'])
enum('MarketStatus',['PRE_OPEN_START','PRE_OPEN_END','NORMAL_OPEN','NORMAL_CLOSE','CLOSING_START','CLOSING_END'])
m=msg('LTPC');field(m,'ltp',1,F.TYPE_DOUBLE);field(m,'ltt',2,F.TYPE_INT64);field(m,'ltq',3,F.TYPE_INT64);field(m,'cp',4,F.TYPE_DOUBLE)
m=msg('Feed');field(m,'ltpc',1,F.TYPE_MESSAGE,'.quantforge.feed.LTPC')
m=msg('MarketInfo');mapfield(m,'segmentStatus',1,F.TYPE_ENUM,'.quantforge.feed.MarketStatus')
m=msg('FeedResponse');field(m,'type',1,F.TYPE_ENUM,'.quantforge.feed.Type');mapfield(m,'feeds',2,F.TYPE_MESSAGE,'.quantforge.feed.Feed');field(m,'currentTs',3,F.TYPE_INT64);field(m,'marketInfo',4,F.TYPE_MESSAGE,'.quantforge.feed.MarketInfo')
pool=descriptor_pool.DescriptorPool();pool.Add(p)
FeedResponse=message_factory.GetMessageClass(pool.FindMessageTypeByName('quantforge.feed.FeedResponse'))

def decode_frame(frame):
    if not isinstance(frame,bytes): raise ValueError('Expected binary Upstox Protobuf frame')
    response=FeedResponse();response.ParseFromString(frame)
    return MessageToDict(response)

def subscription(keys):
    return json.dumps({'guid':uuid.uuid4().hex,'method':'sub','data':{'mode':'ltpc','instrumentKeys':keys}},separators=(',',':')).encode('utf-8')
