import { useEffect, useRef } from "react";
import MessageBubble from "./MessageBubble.jsx";

export default function ChatWindow({ messages, pending }) {
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, pending]);

  return (
    <section className="chat-window" aria-live="polite">
      <div className="chat-column">
        {messages.length === 0 && !pending && (
          <div className="welcome">
            <h2>Ask questions about your database</h2>
            <p>The agent inspects the schema, writes SQL and explains the result.</p>
          </div>
        )}

        {messages.map((message) => (
          <MessageBubble key={message.id} message={message} />
        ))}

        {pending && (
          <div className="message-row assistant">
            <div className="bubble assistant loading" aria-label="Agent is thinking">
              <span className="dot" />
              <span className="dot" />
              <span className="dot" />
            </div>
          </div>
        )}
        <div ref={endRef} />
      </div>
    </section>
  );
}
