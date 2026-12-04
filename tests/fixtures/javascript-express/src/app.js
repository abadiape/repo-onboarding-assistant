import express from "express";
import api from "./api/index.js";

const app = express();

app.get("/", (_request, response) => {
  response.json({ ready: true });
});

app.use("/api/v1", api);

export default app;
