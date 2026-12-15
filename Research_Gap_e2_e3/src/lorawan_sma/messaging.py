from dataclasses import dataclass,asdict
from datetime import datetime,timezone
import json,queue,threading,time,uuid,socket
import paho.mqtt.client as mqtt

@dataclass
class Message:
    source: str
    value: object
    unit: str='1'
    cycle: str='0'
    kind: str='state'
    ts: str=''
    message_id: str=''
    def to_dict(self):
        d=asdict(self);d['ts']=self.ts or datetime.now(timezone.utc).isoformat();d['message_id']=self.message_id or str(uuid.uuid4());d['schema_version']='1.0';return d

class MqttClient:
    def __init__(self, agent_id, prefix, host='127.0.0.1',port=18883, log_path=None):
        self.agent_id,self.prefix=agent_id,prefix
        self.handlers=[];self.exact_handlers={};self.responses={};self.lock=threading.Lock();self.connected=threading.Event();self.subscribed=threading.Event()
        self.log=open(log_path,'w',encoding='utf8') if log_path else None
        self.sent=0;self.received=0;self.errors=[]
        self.client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id=prefix.replace('/','-')+'-'+agent_id,protocol=mqtt.MQTTv311)
        self.client.will_set(prefix+'/sma/agent/'+agent_id+'/statut',json.dumps(Message(agent_id,'offline',kind='lwt').to_dict()),qos=1,retain=True)
        self.client.on_connect=self._connect;self.client.on_subscribe=lambda *args:self.subscribed.set();self.client.on_message=self._message
        self.client.connect(host,port,keepalive=5)
        self.client.socket().setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        self.client.loop_start()
        if not self.connected.wait(8) or not self.subscribed.wait(8): raise TimeoutError('MQTT connection/subscription failed')
        self.publish('sma/agent/'+agent_id+'/statut',Message(agent_id,'online'),retain=True)
    def _connect(self,client,userdata,flags,reason,properties):
        if reason.is_failure: self.errors.append(str(reason));return
        client.subscribe(self.prefix+'/#',qos=1);self.connected.set()
    def _message(self,client,userdata,msg):
        try:
            data=json.loads(msg.payload);topic=msg.topic[len(self.prefix)+1:];self.received+=1
            if self.log:self.log.write(json.dumps({'topic':topic,'qos':msg.qos,'retain':msg.retain,'payload':data})+'\n')
            correlation=data.get('correlation')
            if correlation in self.responses and data.get('kind') in ('response','ack'):self.responses[correlation].put(data)
            for handler in tuple(self.exact_handlers.get(topic,[])):handler(topic,data)
            for pattern,handler in tuple(self.handlers):
                if mqtt.topic_matches_sub(pattern,topic):handler(topic,data)
        except Exception as exc:self.errors.append(repr(exc))
    def register(self,pattern,handler):
        if '+' in pattern or '#' in pattern:self.handlers.append((pattern,handler))
        else:self.exact_handlers.setdefault(pattern,[]).append(handler)
    def publish(self,topic,message,qos=1,retain=False,correlation=None):
        data=message.to_dict() if isinstance(message,Message) else dict(message)
        if correlation:data['correlation']=correlation
        self.sent+=1;self.client.publish(self.prefix+'/'+topic,json.dumps(data,separators=(',',':')),qos=qos,retain=retain)
    def request(self,topic,value,source='server',timeout=15):
        key=str(uuid.uuid4());q=queue.Queue();self.responses[key]=q
        self.publish(topic,Message(source,value,kind='request'),correlation=key)
        try:return q.get(timeout=timeout)
        finally:self.responses.pop(key,None)
    def reply(self,request,value,source):
        self.publish('rpc/reply',Message(source,value,cycle=request.get('cycle','0'),kind='response'),correlation=request['correlation'])
    def abort(self):
        # No MQTT DISCONNECT: triggers the broker's actual Last Will publication.
        sock=self.client.socket()
        if sock:
            try:sock.shutdown(socket.SHUT_RDWR)
            except OSError:pass
            sock.close()
        self.client.loop_stop()
        if self.log:self.log.close();self.log=None
    def close(self):
        self.publish('sma/agent/'+self.agent_id+'/statut',Message(self.agent_id,'offline',kind='graceful'),retain=True)
        self.client.disconnect();self.client.loop_stop()
        if self.log:self.log.close();self.log=None
