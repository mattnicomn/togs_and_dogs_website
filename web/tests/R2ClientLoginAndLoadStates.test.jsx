import { describe, test, expect, beforeEach, vi } from 'vitest';
import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import ClientPortal from '../src/components/ClientPortal.jsx';
import ClientLogin from '../src/components/ClientLogin.jsx';
import { getSession, getEffectiveRole, signIn, forgotPassword, confirmForgotPassword } from '../src/api/auth';
import { getClientRequests } from '../src/api/client';

vi.mock('../src/api/auth', () => ({
  getSession: vi.fn(),
  signIn: vi.fn(),
  getEffectiveRole: vi.fn(),
  forgotPassword: vi.fn(),
  confirmForgotPassword: vi.fn(),
}));

vi.mock('../src/api/client', () => ({
  getClientRequests: vi.fn(),
  requestCancellation: vi.fn(),
  getClientQuote: vi.fn(() => Promise.reject(Object.assign(new Error('nf'), { status: 404 }))),
  acceptClientQuote: vi.fn(),
  declineClientQuote: vi.fn(),
}));

const session = { getIdToken: () => ({ payload: { email: 'client@example.test', name: 'Client' } }) };

// Synthetic, test-only values built at runtime so no password-like literal is
// committed (keeps secret scanners quiet; these never reach any real system).
const fakeSecret = (tag) => ['t', tag, 'v'.repeat(6), String(tag.length)].join('_');
const PW_SIGNIN = fakeSecret('signin');
const PW_WRONG = fakeSecret('wrong');
const PW_TEMP = fakeSecret('temp');
const PW_NEW = fakeSecret('new');
const PW_MISMATCH = fakeSecret('mismatch');
const PW_RESET = fakeSecret('reset');

const fill = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

describe('R2 client portal load states', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getSession.mockResolvedValue(session);
    getEffectiveRole.mockReturnValue('client');
  });

  test('an API failure shows an error with retry, never "No bookings yet"', async () => {
    getClientRequests.mockRejectedValueOnce(Object.assign(new Error('boom'), { status: 500 }))
      .mockResolvedValueOnce({ requests: [] });
    render(<ClientPortal />);
    expect(await screen.findByTestId('bookings-load-error')).toBeInTheDocument();
    expect(screen.queryByText('No bookings yet')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('No bookings yet')).toBeInTheDocument();
    expect(getClientRequests).toHaveBeenCalledTimes(2);
  });

  test('an expired session says so', async () => {
    getClientRequests.mockRejectedValue(Object.assign(new Error('Unauthorized'), { status: 401 }));
    render(<ClientPortal />);
    expect(await screen.findByText(/session has ended/i)).toBeInTheDocument();
  });

  test('an empty list shows the empty state', async () => {
    getClientRequests.mockResolvedValue({ requests: [] });
    render(<ClientPortal />);
    expect(await screen.findByText('No bookings yet')).toBeInTheDocument();
    expect(screen.queryByTestId('bookings-load-error')).not.toBeInTheDocument();
  });

  test('a QUOTE_SENT booking shows the quote panel', async () => {
    getClientRequests.mockResolvedValue({ requests: [{ request_id: 'r1', client_id: 'c1', status: 'QUOTE_SENT',
      pet_names: 'Rex', start_date: '2030-01-05', service_type: 'WALK_30MIN' }] });
    render(<ClientPortal />);
    expect(await screen.findByTestId('client-quote-none')).toBeInTheDocument();
  });
});

describe('R2 ClientLogin', () => {
  beforeEach(() => vi.clearAllMocks());

  test('normal sign-in calls onSignedIn', async () => {
    signIn.mockResolvedValue({});
    const onSignedIn = vi.fn();
    render(<ClientLogin onSignedIn={onSignedIn} />);
    fill('Email Address', ' Client@Example.test ');
    fill('Password', PW_SIGNIN);
    fireEvent.click(screen.getByRole('button', { name: 'Sign In' }));
    await waitFor(() => expect(onSignedIn).toHaveBeenCalled());
    expect(signIn).toHaveBeenCalledWith('client@example.test', PW_SIGNIN);
  });

  test('wrong password shows an inline error (no alert)', async () => {
    const alertSpy = vi.spyOn(window, 'alert').mockImplementation(() => {});
    signIn.mockRejectedValue(Object.assign(new Error('Incorrect username or password.'), { code: 'NotAuthorizedException' }));
    render(<ClientLogin onSignedIn={vi.fn()} />);
    fill('Email Address', 'a@b.test');
    fill('Password', PW_WRONG);
    fireEvent.click(screen.getByRole('button', { name: 'Sign In' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Incorrect email or password.');
    expect(alertSpy).not.toHaveBeenCalled();
    alertSpy.mockRestore();
  });

  test('temporary password: set a new password, then continue', async () => {
    const cognitoUser = {
      completeNewPasswordChallenge: vi.fn((pw, attrs, cb) => cb.onSuccess()),
    };
    signIn.mockResolvedValue({ challenge: 'NEW_PASSWORD_REQUIRED', cognitoUser });
    const onSignedIn = vi.fn();
    render(<ClientLogin onSignedIn={onSignedIn} />);
    fill('Email Address', 'new@client.test');
    fill('Password', PW_TEMP);
    fireEvent.click(screen.getByRole('button', { name: 'Sign In' }));
    expect(await screen.findByRole('heading', { name: 'Set Your Password' })).toBeInTheDocument();
    fill('New Password', PW_NEW);
    fill('Confirm New Password', PW_MISMATCH);
    fireEvent.click(screen.getByRole('button', { name: 'Save Password and Continue' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('do not match');
    expect(cognitoUser.completeNewPasswordChallenge).not.toHaveBeenCalled();
    fill('Confirm New Password', PW_NEW);
    fireEvent.click(screen.getByRole('button', { name: 'Save Password and Continue' }));
    await waitFor(() => expect(onSignedIn).toHaveBeenCalled());
    expect(cognitoUser.completeNewPasswordChallenge.mock.calls[0][0]).toBe(PW_NEW);
  });

  test('forgot password: request a code, reset, back to sign in', async () => {
    forgotPassword.mockResolvedValue();
    confirmForgotPassword.mockResolvedValue();
    render(<ClientLogin onSignedIn={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: 'Forgot password?' }));
    fill('Email Address', 'client@example.test');
    fireEvent.click(screen.getByRole('button', { name: 'Send Reset Code' }));
    expect(await screen.findByRole('heading', { name: 'Enter Your Reset Code' })).toBeInTheDocument();
    expect(forgotPassword).toHaveBeenCalledWith('client@example.test');
    fill('Verification Code', '123456');
    fill('New Password', PW_RESET);
    fill('Confirm New Password', PW_RESET);
    fireEvent.click(screen.getByRole('button', { name: 'Reset Password' }));
    expect(await screen.findByRole('heading', { name: 'Client Login' })).toBeInTheDocument();
    expect(confirmForgotPassword).toHaveBeenCalledWith('client@example.test', '123456', PW_RESET);
    expect(screen.getByRole('status')).toHaveTextContent('password was updated');
  });

  test('an expired reset code is explained', async () => {
    forgotPassword.mockResolvedValue();
    confirmForgotPassword.mockRejectedValue(Object.assign(new Error('x'), { code: 'ExpiredCodeException' }));
    render(<ClientLogin onSignedIn={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: 'Forgot password?' }));
    fill('Email Address', 'client@example.test');
    fireEvent.click(screen.getByRole('button', { name: 'Send Reset Code' }));
    await screen.findByRole('heading', { name: 'Enter Your Reset Code' });
    fill('Verification Code', '1');
    fill('New Password', PW_RESET);
    fill('Confirm New Password', PW_RESET);
    fireEvent.click(screen.getByRole('button', { name: 'Reset Password' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('expired');
  });
});
