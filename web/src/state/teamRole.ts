// The caller's role on this team, provided by components/TeamGate.tsx once the server says "member". Kept out of the
// component file so React Fast Refresh keeps working (a .tsx file should export components only).
import { createContext, useContext } from "react";
import type { TeamRole } from "./team";

export const RoleContext = createContext<TeamRole | null>(null);
/** The caller's role on this team, or null when unknown (sign-in not required in this build). */
export const useTeamRole = () => useContext(RoleContext);
