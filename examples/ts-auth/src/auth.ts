export class AuthError extends Error {}

export interface Session {
  user: string;
  roles: string[];
}

const TOKENS: Record<string, Session> = {
  "token-admin": { user: "ada", roles: ["admin"] },
  "token-reader": { user: "bob", roles: ["reader"] },
};

export function authenticate(token: string | undefined): Session {
  if (!token) throw new AuthError("missing token");
  const session = TOKENS[token];
  if (!session) throw new AuthError("invalid token");
  return session;
}

export function can(session: Session, action: "read" | "write"): boolean {
  if (action === "read") return true;
  return session.roles.includes("admin");
}

export async function fetchProfile(token: string): Promise<{ user: string }> {
  const s = authenticate(token);
  return { user: s.user };
}
