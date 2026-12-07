import { Suspense } from "react";
import { SearchClient } from "@/components/search/SearchClient";

export default function SearchPage() {
  // useSearchParams (?q=, ?id=) needs a Suspense boundary with Cache Components.
  return (
    <Suspense fallback={null}>
      <SearchClient />
    </Suspense>
  );
}
