import React, { useState } from 'react';
import { signIn, forgotPassword, confirmForgotPassword } from '../api/auth';

/**
 * R2: shared client sign-in for My Bookings and My Pets.
 *
 * Supports the three flows a pilot client can hit:
 *  - normal email + password sign-in;
 *  - first sign-in with a temporary password (Cognito NEW_PASSWORD_REQUIRED);
 *  - forgotten password (emailed code, then a new password).
 *
 * Errors are shown inline (no browser alert). `onSignedIn` is called only after
 * Cognito has a valid session; the parent decides what the role may see.
 */
const MODES = { SIGN_IN: 'SIGN_IN', NEW_PASSWORD: 'NEW_PASSWORD', FORGOT: 'FORGOT', RESET: 'RESET' };

const friendlyAuthError = (err, fallback) => {
  const code = err?.code || err?.name || '';
  if (code === 'NotAuthorizedException') return 'Incorrect email or password.';
  if (code === 'UserNotFoundException') return 'Incorrect email or password.';
  if (code === 'CodeMismatchException') return 'That code is not correct. Check the email and try again.';
  if (code === 'ExpiredCodeException') return 'That code has expired. Request a new one.';
  if (code === 'LimitExceededException' || code === 'TooManyRequestsException') {
    return 'Too many attempts. Please wait a few minutes and try again.';
  }
  if (code === 'InvalidPasswordException') {
    return err?.message || 'That password does not meet the requirements.';
  }
  return err?.message || fallback;
};

const ClientLogin = ({ subtitle = 'Sign in to manage your bookings.', onSignedIn, externalError = null }) => {
  const [mode, setMode] = useState(MODES.SIGN_IN);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [code, setCode] = useState('');
  const [challengeUser, setChallengeUser] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const normalizedEmail = () => email.trim().toLowerCase();

  const resetMessages = () => { setError(null); setNotice(null); };

  const finish = async () => {
    try {
      await onSignedIn?.();
    } catch (err) {
      setError(err?.message || 'Signed in, but your account could not be loaded. Please try again.');
    }
  };

  const handleSignIn = async (e) => {
    e.preventDefault();
    resetMessages();
    setBusy(true);
    try {
      const result = await signIn(normalizedEmail(), password);
      if (result && result.challenge === 'NEW_PASSWORD_REQUIRED') {
        setChallengeUser(result.cognitoUser);
        setPassword('');
        setMode(MODES.NEW_PASSWORD);
        setNotice('Welcome! Please choose your own password to finish setting up your account.');
        return;
      }
      await finish();
    } catch (err) {
      setError(friendlyAuthError(err, 'Sign in failed. Please try again.'));
    } finally {
      setBusy(false);
    }
  };

  const validateNewPassword = () => {
    if (!newPassword) return 'Please enter a new password.';
    if (newPassword.length < 8) return 'Your new password must be at least 8 characters.';
    if (newPassword !== confirmPassword) return 'The passwords do not match.';
    return null;
  };

  const handleNewPassword = (e) => {
    e.preventDefault();
    resetMessages();
    const problem = validateNewPassword();
    if (problem) { setError(problem); return; }
    if (!challengeUser) { setMode(MODES.SIGN_IN); setError('Please sign in again.'); return; }
    setBusy(true);
    challengeUser.completeNewPasswordChallenge(newPassword, {}, {
      onSuccess: async () => {
        setChallengeUser(null);
        setNewPassword('');
        setConfirmPassword('');
        setBusy(false);
        await finish();
      },
      onFailure: (err) => {
        setError(friendlyAuthError(err, 'Your new password could not be saved.'));
        setBusy(false);
      },
    });
  };

  const handleForgot = async (e) => {
    e.preventDefault();
    resetMessages();
    if (!normalizedEmail()) { setError('Please enter your email address.'); return; }
    setBusy(true);
    try {
      await forgotPassword(normalizedEmail());
      setMode(MODES.RESET);
      setNotice('If an account exists for that email, we sent a verification code. Enter it below with your new password.');
    } catch (err) {
      setError(friendlyAuthError(err, 'We could not send a reset code. Please try again.'));
    } finally {
      setBusy(false);
    }
  };

  const handleReset = async (e) => {
    e.preventDefault();
    resetMessages();
    if (!code.trim()) { setError('Please enter the verification code from your email.'); return; }
    const problem = validateNewPassword();
    if (problem) { setError(problem); return; }
    setBusy(true);
    try {
      await confirmForgotPassword(normalizedEmail(), code.trim(), newPassword);
      setCode('');
      setNewPassword('');
      setConfirmPassword('');
      setMode(MODES.SIGN_IN);
      setNotice('Your password was updated. Please sign in with your new password.');
    } catch (err) {
      setError(friendlyAuthError(err, 'Your password could not be reset.'));
    } finally {
      setBusy(false);
    }
  };

  const goTo = (next) => { resetMessages(); setMode(next); };

  const shownError = error || externalError;
  const title = {
    [MODES.SIGN_IN]: 'Client Login',
    [MODES.NEW_PASSWORD]: 'Set Your Password',
    [MODES.FORGOT]: 'Reset Your Password',
    [MODES.RESET]: 'Enter Your Reset Code',
  }[mode];

  return (
    <div className="card login-card client-login" style={{ maxWidth: '400px', margin: '80px auto', padding: '40px' }}>
      <h2 style={{ textAlign: 'center', marginBottom: '12px' }}>{title}</h2>
      {mode === MODES.SIGN_IN && (
        <p style={{ textAlign: 'center', color: 'var(--text-muted)', marginBottom: '24px' }}>{subtitle}</p>
      )}
      {shownError && (
        <p role="alert" className="login-error" style={{ color: 'var(--warning-color, #c0392b)', textAlign: 'center', marginBottom: '16px' }}>
          {shownError}
        </p>
      )}
      {notice && (
        <p role="status" className="login-notice" style={{ textAlign: 'center', marginBottom: '16px' }}>{notice}</p>
      )}

      {mode === MODES.SIGN_IN && (
        <form onSubmit={handleSignIn} noValidate>
          <div className="field" style={{ marginBottom: '16px' }}>
            <label htmlFor="client-login-email">Email Address</label>
            <input id="client-login-email" type="email" placeholder="alex@example.com" value={email}
              onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />
          </div>
          <div className="field" style={{ marginBottom: '24px' }}>
            <label htmlFor="client-login-password">Password</label>
            <input id="client-login-password" type="password" value={password}
              onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" />
          </div>
          <button type="submit" className="button-primary" style={{ width: '100%', padding: '14px' }}
            disabled={busy || !email.trim() || !password}>
            {busy ? 'Signing in…' : 'Sign In'}
          </button>
          <p style={{ textAlign: 'center', marginTop: '16px' }}>
            <button type="button" className="link-button" onClick={() => goTo(MODES.FORGOT)}>
              Forgot password?
            </button>
          </p>
        </form>
      )}

      {mode === MODES.NEW_PASSWORD && (
        <form onSubmit={handleNewPassword} noValidate>
          <div className="field" style={{ marginBottom: '16px' }}>
            <label htmlFor="client-new-password">New Password</label>
            <input id="client-new-password" type="password" value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)} required autoComplete="new-password" />
          </div>
          <div className="field" style={{ marginBottom: '24px' }}>
            <label htmlFor="client-confirm-password">Confirm New Password</label>
            <input id="client-confirm-password" type="password" value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)} required autoComplete="new-password" />
          </div>
          <button type="submit" className="button-primary" style={{ width: '100%', padding: '14px' }} disabled={busy}>
            {busy ? 'Saving…' : 'Save Password and Continue'}
          </button>
        </form>
      )}

      {mode === MODES.FORGOT && (
        <form onSubmit={handleForgot} noValidate>
          <p style={{ color: 'var(--text-muted)', marginBottom: '16px' }}>
            Enter your email and we will send you a code to reset your password.
          </p>
          <div className="field" style={{ marginBottom: '24px' }}>
            <label htmlFor="client-forgot-email">Email Address</label>
            <input id="client-forgot-email" type="email" value={email}
              onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />
          </div>
          <button type="submit" className="button-primary" style={{ width: '100%', padding: '14px' }} disabled={busy}>
            {busy ? 'Sending…' : 'Send Reset Code'}
          </button>
          <p style={{ textAlign: 'center', marginTop: '16px' }}>
            <button type="button" className="link-button" onClick={() => goTo(MODES.SIGN_IN)}>Back to sign in</button>
          </p>
        </form>
      )}

      {mode === MODES.RESET && (
        <form onSubmit={handleReset} noValidate>
          <div className="field" style={{ marginBottom: '16px' }}>
            <label htmlFor="client-reset-code">Verification Code</label>
            <input id="client-reset-code" type="text" inputMode="numeric" value={code}
              onChange={(e) => setCode(e.target.value)} required autoComplete="one-time-code" />
          </div>
          <div className="field" style={{ marginBottom: '16px' }}>
            <label htmlFor="client-reset-password">New Password</label>
            <input id="client-reset-password" type="password" value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)} required autoComplete="new-password" />
          </div>
          <div className="field" style={{ marginBottom: '24px' }}>
            <label htmlFor="client-reset-confirm">Confirm New Password</label>
            <input id="client-reset-confirm" type="password" value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)} required autoComplete="new-password" />
          </div>
          <button type="submit" className="button-primary" style={{ width: '100%', padding: '14px' }} disabled={busy}>
            {busy ? 'Saving…' : 'Reset Password'}
          </button>
          <p style={{ textAlign: 'center', marginTop: '16px' }}>
            <button type="button" className="link-button" onClick={() => goTo(MODES.SIGN_IN)}>Back to sign in</button>
          </p>
        </form>
      )}
    </div>
  );
};

export default ClientLogin;
