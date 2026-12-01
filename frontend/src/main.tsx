import { Component, StrictMode, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router";
import { ApiError } from "./api";
import { App } from "./app";
import { ErrorPage } from "./ui";
import "./styles.css";

const sessionKey = ["/api/auth/me"];
function recheckSession(error: unknown) {
  if (error instanceof ApiError && error.status === 401 && client.getQueryData(sessionKey)) {
    void client.invalidateQueries({ queryKey: sessionKey });
  }
}

const client = new QueryClient({
  queryCache: new QueryCache({ onError: (error, query) => {
    if (query.queryKey[0] !== sessionKey[0]) recheckSession(error);
  } }),
  mutationCache: new MutationCache({ onError: recheckSession }),
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      retry: (count, error) => count < 1 && !(error instanceof ApiError && error.status < 500),
    },
  },
});

class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    return this.state.failed ? <ErrorPage status={500} /> : this.props.children;
  }
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <BrowserRouter><ErrorBoundary><App /></ErrorBoundary></BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
