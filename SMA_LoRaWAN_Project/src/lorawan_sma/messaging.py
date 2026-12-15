
"""Reliable MQTT 3.1.1 transport for the LoRaWAN multi-agent simulator."""

from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import json
import queue
import socket
import threading
import time
import uuid

import paho.mqtt.client as mqtt


@dataclass
class Message:
    source: str
    value: object
    unit: str = "1"
    cycle: str = "0"
    kind: str = "state"
    ts: str = ""
    message_id: str = ""

    def to_dict(self):
        data = asdict(self)
        data["ts"] = self.ts or datetime.now(timezone.utc).isoformat()
        data["message_id"] = self.message_id or str(uuid.uuid4())
        data["schema_version"] = "1.0"
        return data


class MqttClient:
    """
    MQTT 3.1.1 client.

    Each client owns one TCP session. A session can multiplex several
    logical agents. Gateway clients use independent sessions and LWT.
    """

    def __init__(
        self,
        agent_id,
        prefix,
        host="127.0.0.1",
        port=18883,
        log_path=None,
        connect_timeout=8,
    ):
        self.agent_id = str(agent_id)
        self.prefix = prefix.strip("/")
        self.host = host
        self.port = int(port)

        if not self.prefix:
            raise ValueError("MQTT topic prefix cannot be empty")

        if not 1 <= self.port <= 65535:
            raise ValueError("MQTT port must be between 1 and 65535")

        self.handlers = []
        self.exact_handlers = {}
        self.responses = {}

        self.lock = threading.RLock()
        self.log_lock = threading.Lock()
        self.connected = threading.Event()
        self.subscribed = threading.Event()

        self.sent = 0
        self.received = 0
        self.errors = []
        self.closed = False
        self.aborted = False

        self.log = None
        if log_path is not None:
            log_path = str(log_path)
            self.log = open(log_path, "w", encoding="utf-8")

        client_id = (
            self.prefix.replace("/", "-")
            + "-"
            + self.agent_id
        )

        self.client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id,
            protocol=mqtt.MQTTv311,
        )

        will = Message(
            self.agent_id,
            "offline",
            kind="lwt",
        )

        self.client.will_set(
            self.prefix + "/sma/agent/" + self.agent_id + "/statut",
            json.dumps(will.to_dict()),
            qos=1,
            retain=True,
        )

        self.client.on_connect = self._connect
        self.client.on_subscribe = self._subscribe
        self.client.on_message = self._message
        self.client.on_disconnect = self._disconnect

        try:
            self.client.connect(
                self.host,
                self.port,
                keepalive=5,
            )

            sock = self.client.socket()
            if sock is not None:
                sock.setsockopt(
                    socket.IPPROTO_TCP,
                    socket.TCP_NODELAY,
                    1,
                )

            self.client.loop_start()

            if not self.connected.wait(connect_timeout):
                raise TimeoutError(
                    f"MQTT connection timeout: {self.host}:{self.port}"
                )

            if not self.subscribed.wait(connect_timeout):
                raise TimeoutError(
                    "MQTT subscription timeout for "
                    + self.prefix
                    + "/#"
                )

            self.publish(
                "sma/agent/" + self.agent_id + "/statut",
                Message(self.agent_id, "online"),
                retain=True,
            )

        except Exception:
            self._cleanup_transport()
            raise

    def _add_error(self, error):
        with self.lock:
            self.errors.append(str(error))

    def _connect(
        self,
        client,
        userdata,
        flags,
        reason_code,
        properties,
    ):
        if getattr(reason_code, "is_failure", False):
            self._add_error(
                "MQTT connection refused: " + str(reason_code)
            )
            return

        result, _ = client.subscribe(
            self.prefix + "/#",
            qos=1,
        )

        if result != mqtt.MQTT_ERR_SUCCESS:
            self._add_error(
                "MQTT subscription request failed: "
                + str(result)
            )
            return

        self.connected.set()

    def _subscribe(
        self,
        client,
        userdata,
        mid,
        reason_codes,
        properties,
    ):
        for reason in reason_codes:
            if getattr(reason, "is_failure", False):
                self._add_error(
                    "MQTT subscription rejected: " + str(reason)
                )
                return

        self.subscribed.set()

    def _disconnect(
        self,
        client,
        userdata,
        disconnect_flags,
        reason_code,
        properties,
    ):
        if not self.closed and not self.aborted:
            if getattr(reason_code, "is_failure", False):
                self._add_error(
                    "Unexpected MQTT disconnection: "
                    + str(reason_code)
                )

    def _write_log(self, topic, message):
        if self.log is None:
            return

        event = {
            "topic": topic,
            "qos": message.qos,
            "retain": message.retain,
            "payload": message.payload_data,
        }

        try:
            with self.log_lock:
                if self.log is not None:
                    self.log.write(
                        json.dumps(event, ensure_ascii=False) + "\n"
                    )
                    self.log.flush()
        except Exception as exc:
            self._add_error("MQTT log error: " + repr(exc))

    def _message(self, client, userdata, mqtt_message):
        try:
            data = json.loads(mqtt_message.payload.decode("utf-8"))

            expected_topic_prefix = self.prefix + "/"

            # Ignore messages belonging to another experiment namespace.
            # They must never be processed by this MQTT client.
            if not mqtt_message.topic.startswith(expected_topic_prefix):
                return

            topic = mqtt_message.topic[len(self.prefix) + 1:]

            with self.lock:
                self.received += 1

            class LoggedMessage:
                pass

            logged = LoggedMessage()
            logged.qos = mqtt_message.qos
            logged.retain = mqtt_message.retain
            logged.payload_data = data

            self._write_log(topic, logged)

            correlation = data.get("correlation")

            if correlation:
                with self.lock:
                    response_queue = self.responses.get(correlation)

                if (
                    response_queue is not None
                    and data.get("kind") in ("response", "ack")
                ):
                    response_queue.put(data)

            with self.lock:
                exact = list(self.exact_handlers.get(topic, []))
                patterns = list(self.handlers)

            for handler in exact:
                try:
                    handler(topic, data)
                except Exception as exc:
                    self._add_error(
                        f"Handler error on {topic}: {repr(exc)}"
                    )

            for pattern, handler in patterns:
                if mqtt.topic_matches_sub(pattern, topic):
                    try:
                        handler(topic, data)
                    except Exception as exc:
                        self._add_error(
                            f"Handler error on {pattern}: {repr(exc)}"
                        )

        except Exception as exc:
            self._add_error(
                "MQTT message processing error: " + repr(exc)
            )

    def register(self, pattern, handler):
        if not callable(handler):
            raise TypeError("MQTT handler must be callable")

        if not isinstance(pattern, str) or not pattern:
            raise ValueError("MQTT topic filter cannot be empty")

        with self.lock:
            if "+" in pattern or "#" in pattern:
                self.handlers.append((pattern, handler))
            else:
                self.exact_handlers.setdefault(
                    pattern, []
                ).append(handler)

    def publish(
        self,
        topic,
        message,
        qos=1,
        retain=False,
        correlation=None,
    ):
        if self.closed or self.aborted:
            raise RuntimeError("Cannot publish: MQTT client is closed")

        if not isinstance(topic, str) or not topic:
            raise ValueError("MQTT topic cannot be empty")

        if topic.startswith("/") or topic.endswith("/"):
            raise ValueError("Use a relative MQTT topic without edge slashes")

        if qos not in (0, 1, 2):
            raise ValueError("MQTT QoS must be 0, 1, or 2")

        if isinstance(message, Message):
            data = message.to_dict()
        elif isinstance(message, dict):
            data = dict(message)
        else:
            raise TypeError("MQTT payload must be Message or dict")

        if correlation is not None:
            data["correlation"] = str(correlation)

        payload = json.dumps(
            data,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )

        result = self.client.publish(
            self.prefix + "/" + topic,
            payload=payload,
            qos=qos,
            retain=retain,
        )

        if result.rc != mqtt.MQTT_ERR_SUCCESS:
            error = (
                "MQTT publish failed for "
                + topic
                + ": "
                + str(result.rc)
            )
            self._add_error(error)
            raise RuntimeError(error)

        with self.lock:
            self.sent += 1

        return result

    def request(
        self,
        topic,
        value,
        source="server",
        timeout=15,
    ):
        if timeout <= 0:
            raise ValueError("Request timeout must be positive")

        correlation = str(uuid.uuid4())
        response_queue = queue.Queue(maxsize=1)

        with self.lock:
            self.responses[correlation] = response_queue

        try:
            self.publish(
                topic,
                Message(
                    source,
                    value,
                    kind="request",
                ),
                correlation=correlation,
            )

            try:
                return response_queue.get(timeout=timeout)
            except queue.Empty:
                raise TimeoutError(
                    f"MQTT request timed out after {timeout}s: {topic}"
                )

        finally:
            with self.lock:
                self.responses.pop(correlation, None)

    def reply(self, request, value, source):
        correlation = request.get("correlation")

        if not correlation:
            raise ValueError(
                "Cannot reply to a message without correlation ID"
            )

        return self.publish(
            "rpc/reply",
            Message(
                str(source),
                value,
                cycle=str(request.get("cycle", "0")),
                kind="response",
            ),
            correlation=correlation,
        )

    def abort(self):
        """
        Close the TCP socket without MQTT DISCONNECT.

        This is intentionally used to trigger the broker's Last Will.
        """
        if self.closed or self.aborted:
            return

        self.aborted = True

        sock = self.client.socket()

        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

            try:
                sock.close()
            except OSError:
                pass

        self.client.loop_stop()

        self._close_log()

    def _close_log(self):
        with self.log_lock:
            if self.log is not None:
                self.log.flush()
                self.log.close()
                self.log = None

    def _cleanup_transport(self):
        try:
            self.client.disconnect()
        except Exception:
            pass

        try:
            self.client.loop_stop()
        except Exception:
            pass

        self._close_log()

    def close(self):
        if self.closed or self.aborted:
            return

        try:
            # Publish graceful offline status before closing the client.
            info = self.publish(
                "sma/agent/" + self.agent_id + "/statut",
                Message(
                    self.agent_id,
                    "offline",
                    kind="graceful",
                ),
                retain=True,
            )

            try:
                info.wait_for_publish(timeout=3)
            except Exception as exc:
                self._add_error(
                    "Could not confirm graceful status publication: "
                    + repr(exc)
                )

        except Exception as exc:
            self._add_error(
                "Could not publish graceful offline status: "
                + repr(exc)
            )

        finally:
            # Mark closed only after attempting the final publication.
            self.closed = True

            try:
                self.client.disconnect()
            except Exception as exc:
                self._add_error(
                    "MQTT disconnect error: " + repr(exc)
                )

            try:
                self.client.loop_stop()
            except Exception as exc:
                self._add_error(
                    "MQTT loop stop error: " + repr(exc)
                )

            self._close_log()
