using System.Reflection.Metadata;
using System.Reflection.Metadata.Ecma335;
using System.Reflection.PortableExecutable;
using System.Text;

// Reads Il2CppInterop's generated databases and prints the native call graph.
//   arg0 = interop folder, rest = method name filters (Type.Method or Method)

var interop = args[0];
var filters = args.Skip(1).ToArray();

// ---------- MethodAddressToToken.db ----------
var mapPath = Path.Combine(interop, "MethodAddressToToken.db");
long[] rvas;
int[] tokens;
int[] asmIdx;
var asmNames = new List<string>();
using (var fs = File.OpenRead(mapPath))
using (var br = new BinaryReader(fs, Encoding.UTF8))
{
    int magic = br.ReadInt32(), version = br.ReadInt32();
    int numAsm = br.ReadInt32(), numMethods = br.ReadInt32(), dataOffset = br.ReadInt32();
    if (magic != 1297370453) throw new Exception("bad UMTM magic");
    for (var i = 0; i < numAsm; i++) asmNames.Add(br.ReadString());
    fs.Position = dataOffset;
    rvas = new long[numMethods];
    for (var i = 0; i < numMethods; i++) rvas[i] = br.ReadInt64();
    tokens = new int[numMethods];
    asmIdx = new int[numMethods];
    for (var i = 0; i < numMethods; i++) { tokens[i] = br.ReadInt32(); asmIdx[i] = br.ReadInt32(); }
    Console.Error.WriteLine($"map: v{version} asm={numAsm} methods={numMethods} names={string.Join(", ", asmNames.Select(a => a.Split(',')[0]))}");
}

// ---------- token -> name, per assembly ----------
var nameByAsmToken = new Dictionary<(int asm, int token), string>();
var scanRanges = new Dictionary<string, (int refS, int refE, int xrS, int xrE)>();
var byName = new Dictionary<string, List<(int asm, int token)>>();
for (var a = 0; a < asmNames.Count; a++)
{
    var simple = asmNames[a].Split(',')[0];
    var dll = Path.Combine(interop, simple + ".dll");
    if (!File.Exists(dll)) { Console.Error.WriteLine($"missing {dll}"); continue; }
    using var pe = new PEReader(File.OpenRead(dll));
    var md = pe.GetMetadataReader();
    foreach (var mh in md.MethodDefinitions)
    {
        var m = md.GetMethodDefinition(mh);
        var type = md.GetTypeDefinition(m.GetDeclaringType());
        var ns = md.GetString(type.Namespace);
        var tn = md.GetString(type.Name);
        var declaring = string.IsNullOrEmpty(ns) ? tn : ns + "." + tn;
        var full = declaring + "." + md.GetString(m.Name);
        var token = MetadataTokens.GetToken(mh);
        nameByAsmToken[(a, token)] = full;
        if (!byName.TryGetValue(full, out var bag)) byName[full] = bag = new();
        bag.Add((a, token));
        // decode [CachedScanResults]
        foreach (var ch in m.GetCustomAttributes())
        {
            var ca = md.GetCustomAttribute(ch);
            var ctorName = AttrName(md, ca);
            if (ctorName != "CachedScanResultsAttribute") continue;
            var blob = md.GetBlobReader(ca.Value);
            if (blob.ReadUInt16() != 1) break;
            var named = blob.ReadUInt16();
            int refS = 0, refE = 0, xrS = 0, xrE = 0;
            for (var i = 0; i < named; i++)
            {
                blob.ReadByte();              // 0x53 = field
                var kind = blob.ReadByte();   // 0x08 I4, 0x0A I8
                var fname = blob.ReadSerializedString();
                long val = kind == 0x0A ? blob.ReadInt64() : blob.ReadInt32();
                switch (fname)
                {
                    case "RefRangeStart": refS = (int)val; break;
                    case "RefRangeEnd": refE = (int)val; break;
                    case "XrefRangeStart": xrS = (int)val; break;
                    case "XrefRangeEnd": xrE = (int)val; break;
                }
            }
            scanRanges[full + "#" + token] = (refS, refE, xrS, xrE);
        }
    }
}

static string AttrName(MetadataReader md, CustomAttribute ca)
{
    if (ca.Constructor.Kind == HandleKind.MemberReference)
    {
        var mr = md.GetMemberReference((MemberReferenceHandle)ca.Constructor);
        if (mr.Parent.Kind == HandleKind.TypeReference)
            return md.GetString(md.GetTypeReference((TypeReferenceHandle)mr.Parent).Name);
    }
    else if (ca.Constructor.Kind == HandleKind.MethodDefinition)
    {
        var mdf = md.GetMethodDefinition((MethodDefinitionHandle)ca.Constructor);
        return md.GetString(md.GetTypeDefinition(mdf.GetDeclaringType()).Name);
    }
    return "";
}

// ---------- xref cache ----------
var xrPath = Path.Combine(interop, "MethodXrefScanCache.db");
var raw = File.ReadAllBytes(xrPath);
if (BitConverter.ToInt32(raw, 0) != 1129860437) throw new Exception("bad UMXC magic");
const int hdr = 16, rec = 24;
var count = (raw.Length - hdr) / rec;
Console.Error.WriteLine($"xref records: {count}");
(long addr, long foundAt, byte type) Rec(int i)
{
    var o = hdr + i * rec;
    return (BitConverter.ToInt64(raw, o), BitConverter.ToInt64(raw, o + 8), raw[o + 16]);
}

// rva -> owning method (binary search over sorted rvas)
var order = Enumerable.Range(0, rvas.Length).OrderBy(i => rvas[i]).ToArray();
var sorted = order.Select(i => rvas[i]).ToArray();
string Owner(long rva)
{
    var lo = 0; var hi = sorted.Length;
    while (hi - lo > 1) { var mid = (lo + hi) / 2; if (sorted[mid] > rva) hi = mid; else lo = mid; }
    if (sorted.Length == 0 || rva < sorted[0]) return $"<0x{rva:x}>";
    var i = order[lo];
    var nm = nameByAsmToken.TryGetValue((asmIdx[i], tokens[i]), out var s) ? s : $"tok{tokens[i]:x}";
    var delta = rva - rvas[i];
    return delta == 0 ? nm : $"{nm}+0x{delta:x}";
}
string Exact(long rva)
{
    var lo = 0; var hi = sorted.Length;
    while (hi - lo > 1) { var mid = (lo + hi) / 2; if (sorted[mid] > rva) hi = mid; else lo = mid; }
    if (sorted.Length == 0 || sorted[lo] != rva) return null;
    var i = order[lo];
    return nameByAsmToken.TryGetValue((asmIdx[i], tokens[i]), out var s) ? s : $"tok{tokens[i]:x}";
}

foreach (var filter in filters)
{
    if (filter.StartsWith("@@"))
    {
        var typeWant = filter.Substring(2);
        var dll = Path.Combine(interop, "Assembly-CSharp.dll");
        using var pe2 = new PEReader(File.OpenRead(dll));
        var md2 = pe2.GetMetadataReader();
        foreach (var th in md2.TypeDefinitions)
        {
            var td = md2.GetTypeDefinition(th);
            var tn = md2.GetString(td.Name);
            if (tn != typeWant) continue;
            var ns2 = md2.GetString(td.Namespace);
            Console.WriteLine($"=== {(ns2.Length > 0 ? ns2 + "." : "")}{tn}");
            foreach (var mh2 in td.GetMethods())
            {
                var m2 = md2.GetMethodDefinition(mh2);
                var ps = new List<string>();
                foreach (var ph in m2.GetParameters())
                {
                    var p = md2.GetParameter(ph);
                    if (p.SequenceNumber == 0) continue;
                    ps.Add($"{p.SequenceNumber}:{md2.GetString(p.Name)}");
                }
                Console.WriteLine($"    {md2.GetString(m2.Name)}({string.Join(", ", ps)})");
            }
        }
        continue;
    }
    if (filter.StartsWith("@"))
    {
        var want = filter.Substring(1);
        for (var i = 0; i < rvas.Length; i++)
        {
            if (!nameByAsmToken.TryGetValue((asmIdx[i], tokens[i]), out var nm)) continue;
            if (Match(nm, want) || nm.Contains(want, StringComparison.Ordinal))
                Console.WriteLine($"RVA 0x{rvas[i]:x}  {nm}");
        }
        continue;
    }
    var hits = scanRanges.Keys.Where(k => Match(k.Split('#')[0], filter)).OrderBy(k => k).ToList();
    if (hits.Count == 0) { Console.WriteLine($"### {filter}: no method with scan results"); continue; }
    foreach (var key in hits)
    {
        var (refS, refE, xrS, xrE) = scanRanges[key];
        var nm = key.Split('#')[0];
        Console.WriteLine($"### {nm}   callers={refE - refS} xrefs={xrE - xrS}");
        var callers = new SortedSet<string>();
        for (var i = refS; i < refE; i++)
        {
            var r = Rec(i);
            if (r.type != 1) continue;
            callers.Add(Owner(r.foundAt).Split('+')[0]);
        }
        foreach (var c in callers) Console.WriteLine($"    <- {c}");
        var ordered = new List<(long at, string name)>();
        for (var i = xrS; i < xrE; i++)
        {
            var r = Rec(i);
            if (r.type != 1) continue;
            var t = Exact(r.addr);
            if (t != null) ordered.Add((r.foundAt, t));
        }
        if (Environment.GetEnvironmentVariable("XREF_ORDERED") == "1")
            foreach (var c in ordered.OrderBy(x => x.at)) Console.WriteLine($"    -> +0x{c.at:x} {c.name}");
        else
            foreach (var c in new SortedSet<string>(ordered.Select(x => x.name))) Console.WriteLine($"    -> {c}");
    }
}

static bool Match(string full, string filter)
{
    if (full.Equals(filter, StringComparison.Ordinal)) return true;
    return full.EndsWith("." + filter, StringComparison.Ordinal);
}
