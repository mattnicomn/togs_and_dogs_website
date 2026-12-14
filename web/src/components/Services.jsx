import { Link } from 'react-router-dom';
import { siteContent } from '../config/siteContent';


const Services = () => {
  return (
    <div className="services-page">
      <section className="section">
        <div className="container">
          <span className="badge">Services</span>
          <h1>Pet care from {siteContent.brandName}</h1>
          <p className="subtitle" style={{ maxWidth: '600px', margin: '24px auto' }}>
            Request any of these services and we will get back to you.
          </p>

          <div className="grid grid-3" style={{ marginTop: '64px' }}>
            {siteContent.services.map((service) => (
              <div key={service.id} className="card service-detail-card">
                <div className="media-placeholder" aria-hidden="true">{service.emoji}</div>
                <h3>{service.title}</h3>
                <p>{service.description}</p>
              </div>
            ))}
          </div>
        </div>
      </section>


      <section className="section">
        <div className="container">
          <h2>Ready to book?</h2>
          <p style={{ marginTop: '16px', color: 'var(--text-muted)' }}>New clients start with a Meet &amp; Greet.</p>
          <Link to="/book" className="button-primary" style={{ marginTop: '32px' }}>Request Care</Link>
        </div>
      </section>

      <style dangerouslySetInnerHTML={{ __html: `
        .media-placeholder {
          height: 160px;
          background: var(--bg-warm);
          border-radius: var(--radius-md);
          display: flex;
          align-items: center;
          justify-content: center;
          font-size: 4rem;
          margin-bottom: 24px;
          border: 1px dashed var(--border-soft);
        }
        .price-block {
          margin: 24px 0;
          padding: 16px;
          background: var(--bg-muted);
          border-radius: var(--radius-sm);
        }
        .price {
          font-size: 1.5rem;
          font-weight: 800;
          color: var(--primary);
          display: block;
        }
        .unit {
          font-size: 0.8rem;
          color: var(--text-muted);
          text-transform: uppercase;
          font-weight: 700;
        }
        .feature-list {
          text-align: left;
          padding-left: 20px;
          color: var(--text-muted);
          font-size: 0.95rem;
          line-height: 1.8;
        }
      `}} />
    </div>
  );
};

export default Services;
