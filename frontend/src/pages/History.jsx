import { useEffect, useState } from 'react';
import { Clock, Upload, Trash2, RotateCcw } from 'lucide-react';
import { Link } from 'react-router-dom';
import { listAnalyses, deleteAnalysis } from '../api/client.js';
import { useSettingsStore } from '../store/settings.js';

const TYPE_LABEL = {
  free_body:     'Free-body Diagram',
  circuit:       'Circuit Diagram',
  state_machine: 'State Machine',
};

function formatTime(iso) {
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
    });
  } catch {
    return iso;
  }
}

// Saved server-side (SQLite) — reopening a run re-fetches its extracted
// data and chat transcript from the backend.
export default function History() {
  const { apiUrl } = useSettingsStore();
  const [runs, setRuns]   = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  async function refresh() {
    setLoading(true);
    try {
      const analyses = await listAnalyses(apiUrl);
      setRuns(analyses.map((a) => ({
        id: a.id,
        title: TYPE_LABEL[a.diagram_type] || a.diagram_type,
        time: formatTime(a.created_at),
      })));
      setError(null);
    } catch (err) {
      setError(err.message || 'Could not load history.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { refresh(); }, []);

  async function handleDelete(id) {
    setRuns((prev) => prev.filter((r) => r.id !== id));
    try {
      await deleteAnalysis(id, apiUrl);
    } catch {
      refresh(); // revert the optimistic removal if the delete failed
    }
  }

  return (
    <div style={{ padding: '48px 56px 64px', maxWidth: 960, margin: '0 auto' }}>
      <div style={{ marginBottom: 40 }}>
        <p className="eyebrow" style={{ marginBottom: 12 }}>Past runs</p>
        <h1 className="display-lg" style={{ marginBottom: 10 }}>History</h1>
        <p className="body-md">Reopen any previous simulation right from where you left off.</p>
      </div>

      {loading ? null : error ? (
        <p className="body-sm" style={{ color: 'var(--err)' }}>{error}</p>
      ) : runs.length === 0 ? (
        <EmptyState />
      ) : (
        <RunList runs={runs} onDelete={handleDelete} />
      )}
    </div>
  );
}

function EmptyState() {
  return (
    <div
      className="card"
      style={{
        padding: '64px 40px',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        textAlign: 'center',
        gap: 16,
      }}
    >
      <span style={{
        width: 52, height: 52, borderRadius: 14,
        background: 'var(--sunken)', border: '1px solid var(--line)',
        display: 'grid', placeItems: 'center',
        color: 'var(--muted)', fontSize: 22,
      }}>
        <Clock size={22} />
      </span>
      <div>
        <p style={{ fontSize: 16, fontWeight: 600, color: 'var(--ink)', marginBottom: 6 }}>
          Nothing here yet.
        </p>
        <p className="body-sm" style={{ marginBottom: 20 }}>
          After your first analysis, your runs will appear here.
        </p>
      </div>
      <Link to="/new" className="btn btn-primary" id="history-upload-btn">
        <Upload size={15} />
        Upload a page
      </Link>
    </div>
  );
}

function RunList({ runs, onDelete }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {runs.map((run) => (
        <RunRow key={run.id} run={run} onDelete={onDelete} />
      ))}
    </div>
  );
}

function RunRow({ run, onDelete }) {
  return (
    <div className="card" style={{ padding: '12px 16px', display: 'flex', alignItems: 'center', gap: 14 }}>
      {run.thumbnail && (
        <img
          src={run.thumbnail}
          alt=""
          aria-hidden="true"
          style={{ width: 48, height: 36, objectFit: 'cover', borderRadius: 6, flexShrink: 0, border: '1px solid var(--line)' }}
        />
      )}
      <div style={{ flex: 1 }}>
        <p style={{ fontSize: 14, fontWeight: 600, color: 'var(--ink)', marginBottom: 2 }}>{run.title}</p>
        <p className="caption">{run.time}</p>
      </div>
      <Link
        to={`/sim/${run.id}`}
        className="btn btn-ghost btn-sm"
        id={`history-open-${run.id}`}
      >
        <RotateCcw size={13} />
        Open
      </Link>
      <button
        className="btn btn-ghost btn-icon"
        id={`history-delete-${run.id}`}
        type="button"
        aria-label="Delete run"
        style={{ color: 'var(--err)' }}
        onClick={() => onDelete(run.id)}
      >
        <Trash2 size={14} />
      </button>
    </div>
  );
}
