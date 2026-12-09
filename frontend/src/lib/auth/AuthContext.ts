import { createContext } from "react";
import type { SessionStatus } from "./storage";

export interface AuthContextValue {
  status: SessionStatus;
  isAuthenticated: boolean;
  login: (email: string, password: string, remember: boolean) => Promise<void>;
  register: (email: string, password: string, remember: boolean) => Promise<void>;
  logout: () => Promise<void>;
  /** Drops the tokens and every cached answer without calling the API (the account is gone). */
  endSession: () => void;
}

export const AuthContext = createContext<AuthContextValue | null>(null);
