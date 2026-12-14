/**
 * Pilot brand + homepage (2026-12-14, owner decision B1): public pages use the
 * "Togs & Dogs" working brand and publish only verified information — no
 * insurance, certification, photo-update, testimonial, pricing or service-area
 * claims, and no platform jargon.
 */
import React from 'react';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import Home from '../src/components/Home';
import Services from '../src/components/Services';
import PortalGateway from '../src/components/PortalGateway';
import { siteContent } from '../src/config/siteContent';

const FORBIDDEN = [
  /operations platform/i, /Pet Business Platform/i, /insured/i, /bonded/i, /CPR/i, /first[- ]aid/i,
  /certified/i, /GPS/i, /photo/i, /testimonial/i, /Sample Client/i, /What Our Clients Say/i,
  /Service Areas/i, /zip code/i, /hundreds of happy pets/i, /\$\d/, /free Meet/i,
];

const renderIn = (ui) => render(<MemoryRouter>{ui}</MemoryRouter>);

const expectClean = (container) => {
  const text = container.textContent;
  for (const re of FORBIDDEN) expect(text, `found ${re}`).not.toMatch(re);
};

describe('Pilot public content', () => {
  it('uses the Togs & Dogs working brand', () => {
    expect(siteContent.brandName).toBe('Togs & Dogs');
    expect(siteContent).not.toHaveProperty('testimonials');
    expect(siteContent).not.toHaveProperty('serviceAreas');
    for (const s of siteContent.services) {
      expect(s).not.toHaveProperty('price');
      expect(s).not.toHaveProperty('features');
    }
  });

  it('homepage shows how booking works and the main actions, with no unverified claims', () => {
    const { container } = renderIn(<Home />);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Care for your pets');
    expect(screen.getAllByRole('link', { name: /Request Care/ })[0]).toHaveAttribute('href', '/book');
    expect(screen.getByRole('link', { name: 'My Bookings' })).toHaveAttribute('href', '/my-bookings');
    expect(screen.getByRole('link', { name: 'Sign in first' })).toHaveAttribute('href', '/my-bookings?next=/book');
    expect(screen.getByRole('heading', { name: 'How it works' })).toBeInTheDocument();
    expectClean(container);
  });

  it('services page lists services without prices or trust claims', () => {
    const { container } = renderIn(<Services />);
    for (const s of siteContent.services) {
      expect(screen.getByRole('heading', { name: s.title })).toBeInTheDocument();
    }
    expectClean(container);
  });

  it('portal chooser has no platform jargon', () => {
    const { container } = renderIn(<PortalGateway />);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Sign in or request care');
    expectClean(container);
  });
});
