import Ajv2020 from "ajv/dist/2020";
import addFormats from "ajv-formats";
import type {
  Config,
  Context,
  Contracts,
  Event,
  Health,
  Result,
  Code,
} from "./contracts";
export * from "./contracts";
declare const require: (path: string) => unknown;
const schema = require("./schema.json") as {
  $id: string;
  $defs: Record<string, object>;
};
const ajv = addFormats(new Ajv2020({ strict: true, ownProperties: true }));
ajv.addSchema(schema);
export class EMSException extends Error {
  constructor(public readonly code: Code) {
    super(code);
  }
}
export function validate<K extends keyof Contracts>(
  name: K,
  value: unknown,
): value is Contracts[K] {
  if (!Object.hasOwn(schema.$defs, name)) return false;
  return !!ajv.getSchema(schema.$id + "#/$defs/" + name)?.(value);
}

export interface Authorization {
  readonly session_id: string;
  readonly interaction_id: string;
  readonly authorized: boolean;
  readonly consent: boolean;
}
export interface ERSAdapter {
  adapt(
    response: Uint8Array,
    context: Context,
    grant: Authorization,
  ): Promise<Event>;
}
export interface EMS {
  readonly config: Readonly<Config>;
  health(): Health;
  ingest(
    response: Uint8Array,
    context: Context,
    grant: Authorization,
  ): Promise<Result>;
}
// Validate wire values at the host boundary. Admission belongs to the EMS engine.
export function checked<K extends keyof Contracts>(
  name: K,
  value: unknown,
): Contracts[K] {
  if (!validate(name, value))
    throw new EMSException(
      name === "Config" ? "EMS_CONFIGURATION_ERROR" : "EMS_VALIDATION_ERROR",
    );
  return value;
}
export * from "./storage";
export * from "./memory";
export * from "./intelligence";
export * from "./http";
