"use client";

export type EvidenceSource = {
  id?: string;
  title: string;
  url?: string;
  domain?: string;
  published_at?: string | null;
  excerpt?: string;
  source_type?: string;
  is_sample?: boolean;
};

export default function SourceReferenceList({
  sources,
  emptyText = "No supporting sources attached yet.",
  onInsertLink,
}: {
  sources: EvidenceSource[];
  emptyText?: string;
  onInsertLink?: (url: string, title: string) => void;
}) {
  if (!sources || sources.length === 0) {
    return <p className="muted" style={{ margin: 0 }}>{emptyText}</p>;
  }

  return (
    <ul style={{ margin: 0, paddingLeft: 18 }} className="stack source-reference-list">
      {sources.map((source, idx) => {
        const hasUrl = Boolean(source.url && source.url.startsWith("http"));
        const dateText = source.published_at
          ? new Date(source.published_at).toLocaleDateString()
          : "Date unavailable";
        return (
          <li key={source.id || `${source.title}-${idx}`}>
            <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
              <div>
                {hasUrl ? (
                  <a href={source.url} target="_blank" rel="noreferrer">
                    <strong>{source.title || source.url}</strong>
                  </a>
                ) : (
                  <strong>{source.title || "Uploaded / private source"}</strong>
                )}
                <span className="muted" style={{ fontSize: "0.88rem" }}>
                  {" "}— {source.domain || source.source_type || "source"} · {dateText}
                </span>
                {source.is_sample ? <span className="pill" style={{ marginLeft: 6 }}>Seeded demo</span> : null}
                {!hasUrl ? <span className="pill" style={{ marginLeft: 6 }}>Uploaded / non-linked</span> : null}
              </div>
              {hasUrl && onInsertLink ? (
                <button
                  type="button"
                  className="ghost"
                  style={{ padding: "2px 10px", fontSize: "0.8rem" }}
                  onClick={() => onInsertLink(source.url!, source.title || source.url!)}
                >
                  Insert link
                </button>
              ) : null}
            </div>
            {source.excerpt ? (
              <p className="muted" style={{ margin: "4px 0 0", fontSize: "0.9rem" }}>
                {source.excerpt}
              </p>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}
