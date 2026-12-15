"""Real MQTT 3.1.1 broker for local reproduction when Mosquitto is unavailable."""
import asyncio,signal
from amqtt.broker import Broker
async def main():
    broker=Broker({'listeners':{'default':{'type':'tcp','bind':'127.0.0.1:18883'}},'plugins':{'amqtt.plugins.authentication.AnonymousAuthPlugin':{'allow_anonymous':True}}})
    await broker.start();print('MQTT broker listening on 127.0.0.1:18883',flush=True)
    stop=asyncio.Event()
    for s in (signal.SIGINT,signal.SIGTERM):asyncio.get_running_loop().add_signal_handler(s,stop.set)
    await stop.wait();await broker.shutdown()
if __name__=='__main__':asyncio.run(main())
