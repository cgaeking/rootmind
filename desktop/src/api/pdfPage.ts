// Opening a PDF at a page (src-tauri/src/pdfpage.rs).

/**
 * Open the PDF `path` at `page` in the user's default viewer. False when that
 * viewer has no known way to do so; then open the file normally.
 */
export async function openPdfPage(path: string, page: number): Promise<boolean> {
  const { invoke } = await import("@tauri-apps/api/core");
  return invoke<boolean>("open_pdf_page", { path, page });
}
