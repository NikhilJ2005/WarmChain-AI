"use client";

import { getCatalog } from "@/lib/api";
import { useApiData } from "@/lib/useApiData";

export function useCatalog() {
  return useApiData(getCatalog);
}
