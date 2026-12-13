import { BrowserRouter } from "react-router-dom";
import { AppProviders } from "./providers";
import { AppRouter } from "./router";
import IdleSessionGuard from "@/components/auth/IdleSessionGuard";

function App() {
  return (
    <BrowserRouter>
      <AppProviders>
        <IdleSessionGuard />
        <AppRouter />
      </AppProviders>
    </BrowserRouter>
  );
}

export default App;