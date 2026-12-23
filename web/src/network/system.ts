import { en } from "../i18n/en";
import { useAccess } from "./access";

/** Words that fit the computer that GeoDaCat runs on. */
export const useWords = () => en.systems[useAccess().system];
