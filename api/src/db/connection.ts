/**
 * ScyllaDB Connection — manages Cassandra driver client lifecycle.
 */

import cassandra from "cassandra-driver";
import { config } from "../config";

let client: cassandra.Client | null = null;

export async function getClient(): Promise<cassandra.Client> {
  if (client) return client;

  client = new cassandra.Client({
    contactPoints: config.scyllaHosts,
    protocolOptions: { port: config.scyllaPort },
    localDataCenter: "datacenter1",
    keyspace: config.scyllaKeyspace,
    queryOptions: {
      consistency: cassandra.types.consistencies.localOne,
      prepare: true,
    },
  });

  await client.connect();
  console.log(
    `[ScyllaDB] Connected to ${config.scyllaHosts.join(",")} / keyspace: ${config.scyllaKeyspace}`
  );

  return client;
}

export async function closeClient(): Promise<void> {
  if (client) {
    await client.shutdown();
    client = null;
    console.log("[ScyllaDB] Disconnected");
  }
}
