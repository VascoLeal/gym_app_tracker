import { useEffect, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { ApiError } from "../api/client";
import {
  deleteMesocycle,
  listMyMesocycles,
  reorderDraft,
  type Mesocycle,
} from "../api/mesocycles";
import { startSession } from "../api/sessions";
import { ConfirmButton } from "../components/ConfirmButton";
import { finalWeekLabel, positionLabel, statusLabel, weeksLabel } from "../format";

function errorMessage(err: unknown): string {
  return err instanceof ApiError ? err.message : "Something went wrong.";
}

// Which of Home's sections are open, remembered on this phone (C1). Drafts
// start open; History starts closed, since it only grows.
const SECTIONS_STORAGE_KEY = "voacs_home_sections";

interface OpenSections {
  drafts: boolean;
  history: boolean;
}

const DEFAULT_OPEN: OpenSections = { drafts: true, history: false };

function readOpenSections(): OpenSections {
  try {
    const stored = JSON.parse(localStorage.getItem(SECTIONS_STORAGE_KEY) ?? "null") as {
      drafts?: unknown;
      history?: unknown;
    } | null;
    return {
      drafts: typeof stored?.drafts === "boolean" ? stored.drafts : DEFAULT_OPEN.drafts,
      history: typeof stored?.history === "boolean" ? stored.history : DEFAULT_OPEN.history,
    };
  } catch {
    // Unreadable: start from the defaults.
    return DEFAULT_OPEN;
  }
}

function saveOpenSections(sections: OpenSections) {
  try {
    localStorage.setItem(SECTIONS_STORAGE_KEY, JSON.stringify(sections));
  } catch {
    // Storage can be blocked, as in some private modes. The choice then
    // lasts until the app is closed.
  }
}

// A section's heading opens and closes it, like an exercise's name on the
// workout page. Closed, it says how many it holds: "Drafts · 3".
function SectionHeading({
  title,
  count,
  isOpen,
  onToggle,
}: {
  title: string;
  count: number;
  isOpen: boolean;
  onToggle: () => void;
}) {
  return (
    <h2 className="section-heading">
      <button type="button" className="section-toggle" aria-expanded={isOpen} onClick={onToggle}>
        <span className="section-toggle-title">{isOpen ? title : `${title} · ${count}`}</span>
        <span className="exercise-chevron" aria-hidden="true">
          {isOpen ? "▾" : "▸"}
        </span>
      </button>
    </h2>
  );
}

function DraftCard({
  mesocycle,
  index,
  draftCount,
  onEdit,
  onMove,
  onDelete,
}: {
  mesocycle: Mesocycle;
  index: number;
  draftCount: number;
  onEdit: (mesocycleId: number) => void;
  onMove: (mesocycle: Mesocycle, newPosition: number) => void;
  onDelete: (mesocycle: Mesocycle) => Promise<void>;
}) {
  const days = mesocycle.training_days_per_week;
  const daysLabel = `${days} training day${days === 1 ? "" : "s"}`;
  return (
    <div className="mesocycle-card draft-card">
      <div className="draft-card-header">
        <h2>{mesocycle.name}</h2>
        {/* The server lists drafts in the athlete's order; the first is next. */}
        {index === 0 && <span className="set-badge up-next">Up next</span>}
      </div>
      <p className="card-meta">
        Draft · {weeksLabel(mesocycle.number_of_weeks)} · {daysLabel} · Final week:{" "}
        {finalWeekLabel(mesocycle.final_week_strategy)}
      </p>
      <button type="button" onClick={() => onEdit(mesocycle.id)}>
        Continue planning
      </button>
      {/* Delete draft sits at the left however many drafts there are, as
          Stop and Delete do in the viewer; the arrows sit at the right, as
          in the builder (2026-12-09). */}
      <div className="draft-card-actions">
        <ConfirmButton
          label="Delete draft"
          message={`Delete the draft "${mesocycle.name}"? Its training days and plans are erased. This can't be undone.`}
          confirmLabel="Delete draft"
          cancelLabel="Keep it"
          onConfirm={() => onDelete(mesocycle)}
        />
        {draftCount > 1 && (
          <span className="template-exercise-actions draft-order">
            <button
              type="button"
              className="order-button"
              aria-label={`Move ${mesocycle.name} up`}
              disabled={index === 0}
              onClick={() => onMove(mesocycle, index)}
            >
              ↑
            </button>
            <button
              type="button"
              className="order-button"
              aria-label={`Move ${mesocycle.name} down`}
              disabled={index === draftCount - 1}
              onClick={() => onMove(mesocycle, index + 2)}
            >
              ↓
            </button>
          </span>
        )}
      </div>
    </div>
  );
}

export function HomePage({
  onOpenSession,
  onCreateMesocycle,
  onEditMesocycle,
  onViewMesocycle,
  onOpenExerciseLibrary,
  onOpenGymWeights,
}: {
  onOpenSession: (sessionId: number) => void;
  onCreateMesocycle: () => void;
  onEditMesocycle: (mesocycleId: number) => void;
  onViewMesocycle: (mesocycleId: number) => void;
  onOpenExerciseLibrary: () => void;
  onOpenGymWeights: () => void;
}) {
  const { athlete, token, logout } = useAuth();
  const [mesocycles, setMesocycles] = useState<Mesocycle[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isStarting, setIsStarting] = useState(false);
  const [openSections, setOpenSections] = useState(readOpenSections);

  function toggleSection(section: keyof OpenSections) {
    const next = { ...openSections, [section]: !openSections[section] };
    setOpenSections(next);
    saveOpenSections(next);
  }

  function refresh() {
    if (!token) return;
    listMyMesocycles(token)
      .then(setMesocycles)
      .catch((err) => setError(errorMessage(err)));
  }

  // Fetched on mount, and again after a draft is moved or deleted here.
  useEffect(refresh, [token]);

  async function handleStart(mesocycle: Mesocycle) {
    if (!token) return;
    setError(null);
    setIsStarting(true);
    try {
      const session = await startSession(mesocycle.id, token);
      onOpenSession(session.id);
    } catch (err) {
      setError(errorMessage(err));
      // A refusal usually means this screen is out of date, for example a
      // workout was started on another phone: reloading turns the button
      // into Continue Workout, as the message says (B2).
      refresh();
    } finally {
      setIsStarting(false);
    }
  }

  async function handleMove(mesocycle: Mesocycle, newPosition: number) {
    if (!token) return;
    setError(null);
    try {
      await reorderDraft(mesocycle.id, newPosition, token);
      refresh();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function handleDelete(mesocycle: Mesocycle) {
    if (!token) return;
    setError(null);
    try {
      await deleteMesocycle(mesocycle.id, token);
      refresh();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  if (mesocycles === null && !error) {
    return (
      <div className="home-screen">
        <h1>Mesocycle Tracker</h1>
        <p>Loading…</p>
      </div>
    );
  }

  const active = mesocycles?.find((m) => m.status === "active") ?? null;
  const drafts = mesocycles?.filter((m) => m.status === "draft") ?? [];
  // Completed and stopped mesocycles, newest first as the server lists them.
  // Without this list a stopped mesocycle simply vanished, so "keep as
  // history" and "delete" looked the same.
  const finished =
    mesocycles?.filter((m) => m.status === "completed" || m.status === "abandoned") ?? [];
  const nextDay = active?.workout_templates.find((t) => t.id === active.next_workout_template_id);

  return (
    <div className="home-screen">
      <h1>Mesocycle Tracker</h1>
      <p className="home-subtitle">{athlete?.email}</p>

      {error && <p className="auth-error">{error}</p>}

      {active ? (
        <div className="mesocycle-card">
          <h2>{active.name}</h2>
          {active.current_day_number !== null && (
            <p className="position-label">
              {positionLabel(
                active.current_week_number,
                active.current_day_number,
                active.training_days_per_week
              )}
              {nextDay && <span className="card-meta"> · {nextDay.name}</span>}
            </p>
          )}
          <button
            type="button"
            onClick={() =>
              active.in_progress_session_id
                ? onOpenSession(active.in_progress_session_id)
                : handleStart(active)
            }
            disabled={isStarting}
          >
            {active.in_progress_session_id
              ? "Continue Workout"
              : isStarting
                ? "Starting…"
                : "Start Workout"}
          </button>
          <button type="button" className="link-button" onClick={() => onViewMesocycle(active.id)}>
            View mesocycle
          </button>
        </div>
      ) : (
        mesocycles !== null &&
        drafts.length === 0 && <p>No active mesocycle yet — create one to get started.</p>
      )}

      {drafts.length > 0 && (
        <SectionHeading
          title="Drafts"
          count={drafts.length}
          isOpen={openSections.drafts}
          onToggle={() => toggleSection("drafts")}
        />
      )}
      {openSections.drafts &&
        drafts.map((draft, index) => (
          <DraftCard
            key={draft.id}
            mesocycle={draft}
            index={index}
            draftCount={drafts.length}
            onEdit={onEditMesocycle}
            onMove={handleMove}
            onDelete={handleDelete}
          />
        ))}

      <button type="button" onClick={onCreateMesocycle}>
        New mesocycle
      </button>

      {finished.length > 0 && (
        <>
          <SectionHeading
            title="History"
            count={finished.length}
            isOpen={openSections.history}
            onToggle={() => toggleSection("history")}
          />
          {openSections.history && (
            <div className="mesocycle-card history-card">
              {finished.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  className="disclosure history-row"
                  onClick={() => onViewMesocycle(m.id)}
                >
                  <span className="set-label">{m.name}</span>
                  <span className="set-target">
                    {statusLabel(m.status)} · {weeksLabel(m.number_of_weeks)} ·{" "}
                    {m.sessions_completed} workout{m.sessions_completed === 1 ? "" : "s"} done
                  </span>
                </button>
              ))}
            </div>
          )}
        </>
      )}

      <button type="button" className="link-button" onClick={onOpenExerciseLibrary}>
        Exercise library
      </button>

      <button type="button" className="link-button" onClick={onOpenGymWeights}>
        Gym weights
      </button>

      <button type="button" className="link-button" onClick={logout}>
        Log out
      </button>
    </div>
  );
}
