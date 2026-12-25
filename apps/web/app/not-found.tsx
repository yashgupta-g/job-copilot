import Link from "next/link";
import { Card } from "@/components/ui/card";

export default function NotFound() {
  return (
    <Card className="flex flex-col items-center px-6 py-16 text-center">
      <p className="text-[15px] font-medium">Page not found</p>
      <p className="mt-1 text-[13.5px] text-muted-foreground">There is nothing at this address.</p>
      <Link href="/" className="btn btn-outline btn-sm mt-4">
        Back to overview
      </Link>
    </Card>
  );
}
