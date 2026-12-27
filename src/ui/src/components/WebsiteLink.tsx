// Rows saved before the API validated websites can hold any text, so link only
// http(s) URLs and show everything else as plain text.
export function WebsiteLink({ website }: { website: string | null }) {
  if (!website) return <>—</>
  if (!/^https?:\/\//i.test(website)) return <>{website}</>
  return (
    <a
      href={website}
      target="_blank"
      rel="noopener noreferrer"
      className="text-amber-500 hover:underline"
    >
      {website.replace(/^https?:\/\//i, '')}
    </a>
  )
}
