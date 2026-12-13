import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "./AuthContext";
import { loginPath } from "./safeNext";

interface Props {
  children: React.ReactNode;
  requiredRole?: "admin";
}

export function ProtectedRoute({ children, requiredRole }: Props) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <span className="material-symbols-outlined animate-spin text-primary text-3xl">
          progress_activity
        </span>
      </div>
    );
  }

  if (!user) {
    // Après connexion, retour à la page demandée (lien partagé vers un scénario, par exemple).
    return <Navigate to={loginPath(location.pathname, location.search)} replace />;
  }

  if (requiredRole && user.role !== requiredRole) {
    return <Navigate to="/" replace />;
  }

  return <>{children}</>;
}
