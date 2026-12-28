import { useEffect, useRef, useState } from "react";

const retryDelay = (attempt) => Math.min(1000 * (2 ** attempt), 10000);

export function useReconnectSocket(url, onMessage) {
  const onMessageRef = useRef(onMessage);
  const [status, setStatus] = useState("disconnected");

  useEffect(() => {
    onMessageRef.current = onMessage;
  }, [onMessage]);

  useEffect(() => {
    if (!url) {
      setStatus("disconnected");
      return undefined;
    }

    let active = true;
    let attempt = 0;
    let retryTimer;
    let socket;

    function connect() {
      if (!active) return;
      setStatus(attempt === 0 ? "connecting" : "reconnecting");
      socket = new WebSocket(url);
      socket.onopen = () => {
        attempt = 0;
        setStatus("connected");
      };
      socket.onmessage = (event) => {
        let payload;
        try {
          payload = JSON.parse(event.data);
        } catch (error) {
          if (error instanceof SyntaxError) return;
          throw error;
        }
        onMessageRef.current(payload);
      };
      socket.onerror = () => socket.close();
      socket.onclose = () => {
        if (!active) return;
        setStatus("reconnecting");
        retryTimer = window.setTimeout(connect, retryDelay(attempt));
        attempt += 1;
      };
    }

    connect();
    return () => {
      active = false;
      window.clearTimeout(retryTimer);
      socket?.close();
    };
  }, [url]);

  return status;
}
