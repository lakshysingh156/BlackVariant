import { AuthProvider } from "../lib/auth";
import { AppShell } from "./AppShell";

export default function AuthenticatedApp() {
  return (
    <AuthProvider>
      <AppShell />
    </AuthProvider>
  );
}
