import type { ReactNode } from "react";
import { Navigate } from "react-router-dom";
import { useWorkspaceSession } from "../../components/WorkspaceLogin";

export function OwnerOnlyRoute({ children }: { children: ReactNode }) {
  const { isOwner } = useWorkspaceSession();
  if (!isOwner) {
    return <Navigate replace to="/chat" />;
  }
  return <>{children}</>;
}
