import express from "express";
import { Router } from "express";

const app = express();
const apiRouter = Router();
const usersRouter = Router();

usersRouter.get("/", listUsers);
usersRouter.post("/", createUser);
apiRouter.use("/users", usersRouter);
apiRouter.get("/health", healthCheck);
app.use("/api", apiRouter);
app.get("/status", status);

function listUsers(_request: unknown, _response: unknown): void {}
function createUser(_request: unknown, _response: unknown): void {}
function healthCheck(_request: unknown, _response: unknown): void {}
function status(_request: unknown, _response: unknown): void {}

app.listen(3000);
