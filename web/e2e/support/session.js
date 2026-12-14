// Synthetic signed-in sessions for browser acceptance.
// Writes unsigned test tokens to localStorage under the keys amazon-cognito-identity-js
// reads, so getSession() resolves locally without any Cognito call. The tokens are
// test-only (alg "none"); they are never sent anywhere except the mocked /e2e-api.

const CLIENT_ID = 'e2eclientid';

const b64 = (obj) => Buffer.from(JSON.stringify(obj)).toString('base64');
const fakeJwt = (payload) => `${b64({ alg: 'none', typ: 'JWT' })}.${b64(payload)}.e2e`;

export const PERSONAS = {
  owner: { email: 'owner@e2e.test', sub: 'e2e-owner', name: 'Test Owner', groups: ['owner'] },
  staff: { email: 'sitter@e2e.test', sub: 'e2e-staff', name: 'Test Sitter', groups: ['Staff'] },
  client: { email: 'client@e2e.test', sub: 'e2e-client', name: 'Test Client', groups: ['client'] },
};

export async function signInAs(page, personaKey) {
  const persona = PERSONAS[personaKey];
  const now = Math.floor(Date.now() / 1000);
  const exp = now + 3600;
  const common = { sub: persona.sub, 'cognito:groups': persona.groups, iat: now, exp };
  const idToken = fakeJwt({ ...common, email: persona.email, name: persona.name, token_use: 'id',
    aud: CLIENT_ID, 'custom:company_id': 'tog_and_dogs', email_verified: true });
  const accessToken = fakeJwt({ ...common, token_use: 'access', client_id: CLIENT_ID, username: persona.email });
  await page.addInitScript(({ clientId, username, idToken, accessToken }) => {
    const prefix = `CognitoIdentityServiceProvider.${clientId}`;
    window.localStorage.setItem(`${prefix}.LastAuthUser`, username);
    window.localStorage.setItem(`${prefix}.${username}.idToken`, idToken);
    window.localStorage.setItem(`${prefix}.${username}.accessToken`, accessToken);
    window.localStorage.setItem(`${prefix}.${username}.refreshToken`, 'e2e-refresh-token');
    window.localStorage.setItem(`${prefix}.${username}.clockDrift`, '0');
  }, { clientId: CLIENT_ID, username: persona.email, idToken, accessToken });
  return persona;
}
