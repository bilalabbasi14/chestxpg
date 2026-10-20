import { createContext, useContext } from "react";

import { api, type ApiClient } from "./client";

// The client the pages use; tests and later views can provide another one.
export const ApiContext = createContext<ApiClient>(api);

export function useApi(): ApiClient {
  return useContext(ApiContext);
}
