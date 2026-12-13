export type EntryFormat = 'global' | 'esm';

export interface FederationRemote {
  name: string;
  entry: string;
  globalName?: string;
  format?: EntryFormat;
}

export interface FederationShared {
  version: string;
  requiredVersion: string;
  fallback: string;
  singleton?: boolean;
  strictVersion?: boolean;
}

export interface FederationOptions {
  name: string;
  filename?: string;
  format?: EntryFormat;
  publicPath?: string;
  globalName?: string;
  hot?: boolean;
  remotes?: Record<string, FederationRemote>;
  exposes?: Record<string, string>;
  shared?: Record<string, FederationShared>;
}

/** The adapter resolves the bundled native binary and runtime for the consumer. */
export default function federation(
  options: FederationOptions
): [string, FederationOptions & { runtimePath: string }];
