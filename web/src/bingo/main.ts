import raw from "../../bingo/squares.txt?raw";
import "./bingo.css";
import { parsePool } from "./card";
import { mountBingo } from "./page";

mountBingo(document.getElementById("app")!, parsePool(raw), { location, history });
