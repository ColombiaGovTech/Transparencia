import { NextResponse } from "next/server";
import { getConfig } from "@/lib/config";

export const dynamic = "force-dynamic";

export async function GET() {
  const config = getConfig();

  return NextResponse.json(
    {
      message: config.greeting,
      environment: config.environment,
      configFile: process.env.APPSETTINGS_PATH ?? "appsettings.json",
      features: config.features ?? {},
    },
    { headers: { "cache-control": "no-store" } },
  );
}
