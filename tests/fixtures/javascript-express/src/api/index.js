import express from "express";
import emojis from "./emojis.js";

const router = express.Router();

router.get("/", (_request, response) => {
  response.json({ message: "API" });
});

router.use("/emojis", emojis);

export default router;
