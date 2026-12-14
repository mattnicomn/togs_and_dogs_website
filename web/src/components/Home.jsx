import { Link } from 'react-router-dom';
import { siteContent } from '../config/siteContent';

/**
 * Customer homepage (pilot). Content is limited to verified facts about how
 * booking works in this app (owner decision B1): no pricing, insurance,
 * certification, photo-update, testimonial or service-area claims.
 */
const Home = () => {
  return (
    <div className="home-page">
      {/* Hero */}
      <section className="section hero">
        <div className="container">
          <span className="badge">Pet sitting &amp; dog walking</span>
          <h1>Care for your pets, <br />booked in a few steps</h1>
          <p className="hero-subtext">
            Request walks, visits or overnight care from {siteContent.brandName}, then follow your
            bookings in one place.
          </p>
          <div className="hero-actions">
            <Link to="/book" className="button-primary">
              Request Care
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg>
            </Link>
            <Link to="/my-bookings" className="button-secondary">My Bookings</Link>
          </div>
          <p style={{ marginTop: '24px', fontSize: '0.95rem', color: 'var(--text-muted)' }}>
            <strong>Already a client?</strong> <Link to="/my-bookings?next=/book">Sign in first</Link> so your request goes straight to your account.
          </p>
        </div>
      </section>

      {/* Services */}
      <section className="section services" id="services">
        <div className="container">
          <span className="badge">What we do</span>
          <h2 style={{ marginTop: '16px' }}>Services</h2>
          <div className="grid grid-3" style={{ marginTop: '48px' }}>
            {siteContent.services.map((service) => (
              <div key={service.id} className="card service-card">
                <div className="service-emoji" aria-hidden="true">{service.emoji}</div>
                <h3>{service.title}</h3>
                <p>{service.description}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* How it works (matches the booking workflow in this app) */}
      <section className="section how-it-works" id="how-it-works" style={{ background: 'var(--bg-muted)' }}>
        <div className="container">
          <h2>How it works</h2>
          <div className="steps-container" style={{ marginTop: '40px' }}>
            <div className="step">
              <div className="step-number">1</div>
              <h3>Request care</h3>
              <p>Tell us about your pets and the dates you need through the request form.</p>
            </div>
            <div className="step">
              <div className="step-number">2</div>
              <h3>Meet &amp; Greet and quote</h3>
              <p>New clients start with a Meet &amp; Greet. When your quote is ready, you can review and accept it in My Bookings.</p>
            </div>
            <div className="step">
              <div className="step-number">3</div>
              <h3>Visits</h3>
              <p>Once your booking is approved and scheduled, you can see it in My Bookings.</p>
            </div>
          </div>
          <Link to="/book" className="button-primary" style={{ marginTop: '48px' }}>Request Care</Link>
        </div>
      </section>

      {/* FAQ: only questions about how the app works */}
      <section className="section faq" id="faq">
        <div className="container" style={{ maxWidth: '900px' }}>
          <span className="badge">Questions?</span>
          <h2 style={{ marginTop: '16px' }}>Common questions</h2>
          <div className="faq-grid" style={{ marginTop: '48px', textAlign: 'left' }}>
            <div style={{ marginBottom: '32px' }}>
              <h3 className="faq-q">What is a Meet &amp; Greet?</h3>
              <p style={{ color: 'var(--text-muted)', marginTop: '8px' }}>
                An introductory visit where we meet you and your pet before any care starts.
              </p>
            </div>
            <div style={{ marginBottom: '32px' }}>
              <h3 className="faq-q">I&apos;m already a client. How do I book?</h3>
              <p style={{ color: 'var(--text-muted)', marginTop: '8px' }}>
                Sign in to My Bookings first, then choose New Request. Your request goes straight to your account.
              </p>
            </div>
            <div style={{ marginBottom: '32px' }}>
              <h3 className="faq-q">Where do I see my quote?</h3>
              <p style={{ color: 'var(--text-muted)', marginTop: '8px' }}>
                Sign in to My Bookings. When your quote is ready you can accept or decline it there.
              </p>
            </div>
            <div style={{ marginBottom: '32px' }}>
              <h3 className="faq-q">I forgot my password.</h3>
              <p style={{ color: 'var(--text-muted)', marginTop: '8px' }}>
                Choose &quot;Forgot password?&quot; on the sign-in screen and we&apos;ll email you a reset code.
              </p>
            </div>
          </div>
        </div>
      </section>

      <style dangerouslySetInnerHTML={{ __html: `
        .home-page {
          display: flex;
          flex-direction: column;
        }
        .hero {
          padding: 120px 24px;
          background: linear-gradient(135deg, var(--card-bg) 0%, var(--page-bg) 100%);
        }
        .hero h1 {
          max-width: 800px;
          margin: 24px auto;
        }
        .hero-subtext {
          font-size: 1.25rem;
          color: var(--text-secondary);
          max-width: 600px;
          margin: 0 auto 40px;
        }
        .hero-actions {
          display: flex;
          gap: 16px;
          justify-content: center;
          flex-wrap: wrap;
        }
        .service-emoji {
          font-size: 3rem;
          margin-bottom: 20px;
        }
        .steps-container {
          display: grid;
          grid-template-columns: repeat(3, 1fr);
          gap: 40px;
          margin-top: 20px;
        }
        .step-number {
          width: 50px;
          height: 50px;
          background: var(--primary);
          color: white;
          border-radius: 50%;
          display: flex;
          align-items: center;
          justify-content: center;
          font-size: 1.5rem;
          font-weight: 800;
          margin: 0 auto 20px;
        }
        .faq-q {
          font-size: 1.1rem;
        }
        .faq-grid {
          display: grid;
          grid-template-columns: 1fr 1fr;
          gap: 40px;
        }
        @media (max-width: 768px) {
          .hero {
            padding: 72px 16px;
          }
          .steps-container, .faq-grid {
            grid-template-columns: 1fr;
          }
        }
      `}} />
    </div>
  );
};


export default Home;
