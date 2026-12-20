/** The version of the program this page belongs to. Put in when the page is built. */
declare const __VERSION__: string;

declare module "*.md?raw" {
  const text: string;
  export default text;
}
