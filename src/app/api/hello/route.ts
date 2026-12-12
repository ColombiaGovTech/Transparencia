import { NextResponse } from "next/server";
import { getConfig } from "@/lib/config";
import { corsHeaders } from "@/lib/cors";

export const dynamic = "force-dynamic";

export async function OPTIONS(request: Request) {
  return new Response(null, { status: 204, headers: corsHeaders(request) });
}

export async function GET(request: Request) {
  const config = getConfig();
  const headers = corsHeaders(request);
  headers.set("cache-control", "no-store");

  return NextResponse.json(
    {
      message: config.greeting,
      environment: config.environment,
      configFile: process.env.APPSETTINGS_PATH ?? "appsettings.json",
      features: config.features ?? {},
    },
    { headers },
  );
}
