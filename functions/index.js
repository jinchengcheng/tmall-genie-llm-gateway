// EdgeOne Pages 根路径函数（仅 /），其它所有路径由 [[default]].js 兜底处理
export default async function onRequest(context) {
  return new Response(
    JSON.stringify({
      name: "tmall-genie-llm-gateway",
      runtime: "edgeone-pages-edge-function",
      webhook: "POST /aligenie/<ALIGENIE_PATH_TOKEN>",
      health: "GET /healthz",
      cert: "GET|HEAD /aligenie/<hash>.txt",
    }),
    { headers: { "content-type": "application/json; charset=utf-8" } }
  );
}
