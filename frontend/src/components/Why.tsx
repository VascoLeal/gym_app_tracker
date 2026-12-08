import { useState } from "react";

// An explanation behind a tap: there when wanted, without crowding a screen
// that's read mid-workout.
export function Why({ label, text }: { label: string; text: string }) {
  const [isOpen, setIsOpen] = useState(false);
  return (
    <div className="why">
      <button
        type="button"
        className="why-toggle"
        aria-expanded={isOpen}
        onClick={() => setIsOpen(!isOpen)}
      >
        {label}
      </button>
      {isOpen && <p className="why-text">{text}</p>}
    </div>
  );
}
