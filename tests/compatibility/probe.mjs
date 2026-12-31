import * as sdk from "@ovic-labs/eon-ers";
try {
  const runtime = await sdk.ERS.create();
  console.log(
    JSON.stringify({
      version: sdk.version,
      schema: sdk.schemaVersion,
      config: runtime.config,
      errors: process.argv.slice(2).map((name) => new sdk[name]("").code),
    }),
  );
  runtime.close();
} catch (error) {
  if (!(error instanceof sdk.ConfigurationError)) throw error;
  console.log(JSON.stringify({ error: error.code }));
}
