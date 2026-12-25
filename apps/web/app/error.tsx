"use client";

import { ErrorState } from "@/components/ui/states";
import { Card } from "@/components/ui/card";

export default function Error({ error, retry }: { error: unknown; retry: () => void }) {
  const err = error instanceof globalThis.Error ? error : new globalThis.Error("Unexpected error");
  return (
    <Card>
      <ErrorState error={err} onRetry={retry} />
    </Card>
  );
}
