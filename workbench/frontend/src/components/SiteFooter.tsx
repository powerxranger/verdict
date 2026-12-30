import { Link } from 'react-router-dom';
import { BrandMark } from './BrandMark';

export function SiteFooter() {
  return (
    <footer className="site-footer">
      <div className="site-footer-inner">
        <div className="site-footer-brand">
          <BrandMark className="site-footer-mark" tone="paper" />
          <div>
            <div className="site-footer-name">Verdict</div>
            <p className="site-footer-tag">Agent-agnostic evaluation. Public results.</p>
          </div>
        </div>
        <nav className="site-footer-links" aria-label="Footer">
          <Link to="/agents">Public Agents</Link>
          <Link to="/methodology">Methodology</Link>
          <Link to="/#connect">Publish Agent</Link>
        </nav>
      </div>
    </footer>
  );
}
