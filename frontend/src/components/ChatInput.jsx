import { useEffect, useRef, useState } from "react";

export default function ChatInput({ onSend, disabled }) {
  const [value, setValue] = useState("");
  const textareaRef = useRef(null);

  // Auto-grow the textarea up to a limit.
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [value]);

  useEffect(() => {
    if (!disabled) textareaRef.current?.focus();
  }, [disabled]);

  const submit = () => {
    const question = value.trim();
    if (!question || disabled) return;
    onSend(question);
    setValue("");
  };

  const onKeyDown = (event) => {
    // Enter sends; Shift+Enter inserts a newline; ignore while composing (IME).
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  };

  return (
    <form
      className="chat-input"
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <div className="input-shell">
        <textarea
          ref={textareaRef}
          rows={1}
          value={value}
          maxLength={4000}
          placeholder={disabled ? "Waiting for the agent…" : "Ask a question about your data"}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={onKeyDown}
          aria-label="Question"
        />
        <button type="submit" className="send-button" disabled={disabled || !value.trim()}>
          Send
        </button>
      </div>
      <p className="input-hint">Enter to send · Shift+Enter for a new line</p>
    </form>
  );
}
