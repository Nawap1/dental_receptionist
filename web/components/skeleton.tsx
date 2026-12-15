/** Shown by globals.css while a link is loading. Keeps the frame and row height, so nothing jumps when the page arrives. */
export function PageSkeleton() {
  return <div className="page-skeleton" role="status" aria-label="Loading">
    <span className="bone" style={{ width: 190, height: 30 }} /><span className="bone" style={{ width: "min(360px, 70vw)", height: 14, margin: "14px 0 30px" }} />
    <div className="panel">{[62, 48, 55, 40, 58].map(width => <div className="bone-row" key={width}><span className="bone" style={{ width: 64 }} /><span className="bone" style={{ width: `${width}%` }} /></div>)}</div>
  </div>;
}
