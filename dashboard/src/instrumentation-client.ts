import { installClientErrorReporter } from "@/lib/client-errors";

// Next.js runs this file before hydration, so errors during hydration are reported too.
installClientErrorReporter();
