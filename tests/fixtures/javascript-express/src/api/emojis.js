import express from "express";

const router = express.Router();

router.get("/", (_request, response) => {
  response.json(["😀", "😳", "🙄"]);
});

export default router;
