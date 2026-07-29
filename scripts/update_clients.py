import json
import re
from pathlib import Path

# User table contents
table_data = """
1	Apex Physiotherapy & Sports Rehab	Bengaluru	Dr. Rohan Sharma	Founder & CEO	+91 98450 12345	+91 98450 12345	contact@apexphysioblr.com
2	Vanguard Dental & Implant Centre	Delhi	Dr. Amit Verma	Director & CEO	+91 98100 54321	+91 98100 54321	dr.verma@vanguarddental.in
3	Pearl Radiance Dental	Noida	Dr. Nitin Saxena	Director & CEO	+91 98111 88776	+91 98111 88776	nitin@pearlradiancedental.com
4	Japandi Spaces Boutique	Bengaluru	Meera Krishnan	Principal Designer & CEO	+91 99000 98765	+91 99000 98765	meera@japandispaces.com
5	Aesthetic Living Interiors	Noida	Ritu Sehgal	Principal Architect & CEO	+91 98733 22110	+91 98733 22110	ritu@aestheticliving.in
6	Vivid Interiors	Delhi	Rohan Malhotra	CEO & Chief Curator	+91 98999 55443	+91 98999 55443	rohan@vividinteriors.in
7	Noida Spine & Rehab Clinic	Noida	Dr. Alok Tripathi	Founder & CEO	+91 98120 44556	+91 98120 44556	alok@noidaspineandrehab.in
8	Saffron Cloud Catering	Noida	Karan Malhotra	CEO & Marketing Head	+91 98188 12345	+91 98188 12345	karan@saffroncloudcatering.in
9	CyberShield IT Solutions	Noida	Manish Arora	Founder & CEO	+91 98102 99887	+91 98102 99887	manish@cybershield.in
10	Veritas Legal Advisors	Bengaluru	Aditya Hegde	Managing Partner & CEO	+91 96111 22334	+91 96111 22334	aditya@veritaslegalblr.com
11	Capital Tax Consulting	Delhi	CA Nipun Gupta	Managing Partner & CEO	+91 98101 22334	+91 98101 22334	nipun@capitaltax.in
12	NxtGen MSP Partners	Bengaluru	Rajesh Gowda	CEO & Head of Growth	+91 98455 99887	+91 98455 99887	rajesh@nxtgenmsp.in
13	Prime Orthodontics Clinic	Bengaluru	Dr. Kavitha Reddy	Founder & CEO	+91 99800 77665	+91 99800 77665	kavitha@primeortho.in
14	Design Core Labs	Bengaluru	Vikram Razdan	CEO & Marketing Head	+91 98860 11223	+91 98860 11223	vikram@designcorelabs.in
15	Noida CleanTech Solar	Noida	Sanjay Chaturvedi	Managing Director & CEO	+91 98180 77665	+91 98180 77665	sanjay@noidacleantech.com
16	Delhi Wellness Collective	Delhi	Dr. Sameer Malhotra	Founder & Director	+91 98104 33221	+91 98104 33221	sameer@delhiwellness.in
17	BlueSky Corporate Law	Delhi	Neha Bhasin	Marketing Head & Partner	+91 98112 34567	+91 98112 34567	neha@blueskylaw.in
18	Omni IT Solutions	Noida	Amit Bansal	CEO & Growth Lead	+91 98711 55443	+91 98711 55443	amit@omniitsolutions.in
19	Elite Spine & Sports Physio	Bengaluru	Dr. Tarun Nair	Founder & Managing Dir.	+91 99455 11223	+91 99455 11223	tarun@elitesportsphysio.in
20	Bespoke Wedding & Galas	Delhi	Ridhima Kapoor	CEO & Creative Director	+91 98106 88776	+91 98106 88776	ridhima@bespokeweddings.in
21	Delta Commercial Solar	Bengaluru	K. Srinivasan	CEO & Head of Business	+91 98440 88776	+91 98440 88776	srinivasan@deltasolar.in
22	Aura Dental Implantology	Noida	Dr. Ritu Sharma	Director & Founder	+91 98115 66778	+91 98115 66778	dr.ritu@auradentalnoida.in
23	Quantum Physiotherapy	Delhi	Dr. Vikas Kapoor	Founder & MD	+91 98103 44556	+91 98103 44556	vikas@quantumphysio.in
24	Studio Minimalist Design	Delhi	Ananya Sen	CEO & Chief Architect	+91 98189 66778	+91 98189 66778	ananya@studiominimalist.in
25	Bangalore Solar Corp	Bengaluru	Manoj Hegde	CEO & Operations Lead	+91 98452 77889	+91 98452 77889	manoj@bangaloresolar.com
26	Accent Architecture Studio	Delhi	Vikram Sethi	Chief Architect & CEO	+91 98100 88990	+91 98100 88990	sethi@accentarchitecture.in
27	Zenith Digital Systems	Noida	Pranav Gupta	Director & CEO	+91 98114 55667	+91 98114 55667	pranav@zenithsystems.in
28	Meridian Pediatric Care	Bengaluru	Dr. Shalini Hegde	Founder & Director	+91 99001 22334	+91 99001 22334	dr.shalini@meridianped.com
29	Krafted Woods Interior	Delhi	Rahul Ahluwalia	Founder & MD	+91 98105 11223	+91 98105 11223	rahul@kraftedwoods.in
30	Bangalore IT Hub	Bengaluru	Sridhar Murthy	CEO & Managing Partner	+91 98450 99880	+91 98450 99880	sridhar@bangaloreithub.in
31	Spine & Joints Physio	Delhi	Dr. Priya Nair	Lead Physiotherapist & CEO	+91 98711 33445	+91 98711 33445	priya@spinejointphysio.in
32	Urban Edge Landscaping	Noida	Akshay Verma	Managing Director & CEO	+91 98180 33445	+91 98180 33445	akshay@urbanedge.co.in
33	Matrix Corp Services	Delhi	Sameer Joshi	Marketing Head & Partner	+91 98103 66778	+91 98103 66778	joshi@matrixcorp.in
34	Whitefield Dental Clinic	Bengaluru	Dr. Suresh Ram	Director & CEO	+91 98441 55667	+91 98441 55667	dr.suresh@whitefielddental.in
35	Elite Corporate Events	Noida	Rohit Chawla	Founder & MD	+91 98112 44556	+91 98112 44556	rohit@elitecorpevents.in
36	Sigma Tax Advisors	Bengaluru	CA Kiran Kumar	Managing Partner & CEO	+91 96112 88990	+91 96112 88990	kiran@sigmatax.in
37	Infinite Solar Solutions	Noida	Rajeev Ranjan	Managing Director & CEO	+91 98109 22334	+91 98109 22334	rajeev@infinitesolar.co.in
38	Neo Space Architects	Delhi	Meenakshi Sood	CEO & Founder	+91 98118 77889	+91 98118 77889	meenakshi@neospace.in
39	Core Rehab Physiotherapy	Bengaluru	Dr. Vivek Gowda	Founder & Director	+91 99450 66778	+91 99450 66778	vivek@corerehab.in
40	Blue Ribbon Caterers	Delhi	Nitin Kapoor	CEO & Lead Curator	+91 98101 44556	+91 98101 44556	nitin@blueribbon.in
41	Apex Corporate Law	Bengaluru	Arundhati Roy	Managing Partner & CEO	+91 98444 33221	+91 98444 33221	arundhati@apexcorp.law
42	Cyber Sentinel Solutions	Noida	Vinay Pathak	CEO & Head of Growth	+91 98110 55667	+91 98110 55667	vinay@cybersentinel.in
43	HSR Orthodontics	Bengaluru	Dr. Ananya Bhat	Director & Founder	+91 99801 55667	+91 99801 55667	ananya@hsrortho.com
44	Elements Interior Design	Delhi	Arjun Seth	Principal Designer & CEO	+91 98181 22334	+91 98181 22334	arjun@elementsdesign.co.in
45	Noida Green Tech Solar	Noida	Amit Saxena	Founder & MD	+91 98185 88990	+91 98185 88990	amit@noidagreentech.in
46	Core Mental Health Clinic	Delhi	Dr. Pooja Arora	Lead Clinical Dir. & CEO	+91 98106 22334	+91 98106 22334	pooja@corementalhealth.in
47	Legacy CA Partners	Bengaluru	CA Harish Hegde	Managing Partner & CEO	+91 98451 44556	+91 98451 44556	harish@legacyca.in
48	SecureNet Managed IT	Delhi	Gaurav Shrivastava	Founder & CEO	+91 98112 99880	+91 98112 99880	gaurav@securenetit.in
49	Bangalore Joint Clinic	Bengaluru	Dr. Madhavan Pillai	Founder & Director	+91 99451 88776	+91 99451 88776	madhavan@blrjointclinic.com
50	Royal Gourmet Catering	Delhi	Abhinav Singhal	Marketing Head & Director	+91 98104 77889	+91 98104 77889	abhinav@royalgourmet.in
51	Corporate Shield Legal	Noida	Mansi Khanna	Managing Partner & CEO	+91 98113 44556	+91 98113 44556	mansi@corpshield.law
52	Orion Dental Implantology	Bengaluru	Dr. Karthik Raja	Director & CEO	+91 98442 11223	+91 98442 11223	karthik@oriondental.in
53	Space Kraft Studios	Noida	Neha Gupta	Founder & Chief Designer	+91 98182 66778	+91 98182 66778	neha@spacekraft.in
54	Delhi Spine Physiotherapy	Delhi	Dr. Sanjay Dutt	Lead Clinician & CEO	+91 98102 33445	+91 98102 33445	sanjay@delhispine.in
55	Solis Commercial Solar	Bengaluru	R. Ramanathan	Managing Director & CEO	+91 98453 66778	+91 98453 66778	ramanathan@solissolar.in
56	Mind Space Counseling	Noida	Dr. Shruti Sen	Founder & Managing Dir.	+91 98116 88776	+91 98116 88776	shruti@mindspace.in
57	Alpha Corporate CA	Delhi	CA Rohit Mehra	Senior Partner & CEO	+91 98108 55667	+91 98108 55667	rohit@alphaca.co.in
58	Prime Connect IT	Bengaluru	Santosh Kumar	Founder & CEO	+91 98454 22334	+91 98454 22334	santosh@primeconnect.in
59	Indiranagar Kids Clinic	Bengaluru	Dr. Sandhya Rao	Director & Founder	+91 99002 88990	+91 99002 88990	sandhya@kidsclinic.in
60	Signature Spaces Design	Delhi	Sameer Oberoi	CEO & Creative Lead	+91 98183 99880	+91 98183 99880	sameer@signaturespaces.in
61	Noida Physiotherapy Center	Noida	Dr. Rajesh Mishra	Founder & MD	+91 98115 22334	+91 98115 22334	rajesh@noidaphysio.co.in
62	Epic Catering Services	Delhi	Tarun Malhotra	CEO & Lead Curator	+91 98107 11223	+91 98107 11223	tarun@epiccatering.in
63	Bangalore Legal Counsel	Bengaluru	Divya Nair	Managing Partner & CEO	+91 98445 44556	+91 98445 44556	divya@blrlegal.com
64	Secure Tech Solutions	Noida	Akhil Saxena	CEO & Head of Growth	+91 98117 55667	+91 98117 55667	akhil@securetech.co.in
65	Koramangala Dental Clinic	Bengaluru	Dr. Swati Reddy	Director & CEO	+91 99802 22334	+91 99802 22334	swati@koradental.in
66	Concept Studio Designs	Delhi	Varun Chawla	Principal Designer & CEO	+91 98184 11223	+91 98184 11223	varun@conceptstudio.in
67	Green Earth Solar EPC	Noida	Sunil Dutt	Founder & MD	+91 98186 99880	+91 98186 99880	sunil@greenearthsolar.in
68	Positive Minds Psychology	Delhi	Dr. Neha Sharma	Lead Therapist & CEO	+91 98109 44556	+91 98109 44556	neha@positiveminds.in
69	Capital Financial Advisors	Delhi	CA Ajay Gupta	Managing Partner & CEO	+91 98111 66778	+91 98111 66778	ajay@capitalfinancial.in
70	Apex Managed IT Services	Bengaluru	Vignesh Swamy	Founder & CEO	+91 98456 11223	+91 98456 11223	vignesh@apexmanaged.in
71	Jayanagar Orthopedic Clinic	Bengaluru	Dr. S. Radhakrishnan	Founder & Director	+91 99452 33445	+91 99452 33445	radhakrishnan@jayanagarortho.com
72	Elite Taste Caterers	Delhi	Deepak Sethi	Marketing Head & Director	+91 98108 99880	+91 98108 99880	deepak@elitetaste.in
73	Legal Matrix Partners	Noida	Sneha Kapoor	Managing Partner & CEO	+91 98118 22334	+91 98118 22334	sneha@legalmatrix.law
74	Smiles Dental Care	Bengaluru	Dr. Anand Murthy	Director & CEO	+91 98443 66778	+91 98443 66778	anand@smilesdental.in
75	Decor Kraft Interiors	Noida	Pooja Malhotra	Founder & Chief Designer	+91 98185 22334	+91 98185 22334	pooja@decorkraft.in
76	South Delhi Joint Care	Delhi	Dr. Vijay Kapoor	Lead Clinician & CEO	+91 98103 11223	+91 98103 11223	vijay@sdjointcare.in
77	Sunrise Commercial Solar	Bengaluru	N. Balachandran	Managing Director & CEO	+91 98457 44556	+91 98457 44556	balachandran@sunrisesolar.in
78	Serene Therapy Centre	Noida	Dr. Richa Sen	Founder & Managing Dir.	+91 98119 55667	+91 98119 55667	richa@serenetherapy.in
79	Vertex CA Consulting	Delhi	CA Rohit Bansal	Senior Partner & CEO	+91 98112 88990	+91 98112 88990	rohit@vertexca.in
80	Network Core IT Systems	Bengaluru	Rakesh Sharma	Founder & CEO	+91 98458 22334	+91 98458 22334	rakesh@networkcore.in
81	Indiranagar Pediatric Care	Bengaluru	Dr. Meera Reddy	Director & Founder	+91 99003 33445	+91 99003 33445	meera@indiranagarkids.com
82	Studio Arc Designs	Delhi	Rishi Oberoi	CEO & Creative Lead	+91 98187 66778	+91 98187 66778	rishi@studioarc.in
83	Sector 62 Rehab Centre	Noida	Dr. Rajiv Saxena	Founder & MD	+91 98121 44556	+91 98121 44556	rajiv@sector62rehab.in
84	Classic Feast Caterers	Delhi	Pranav Malhotra	CEO & Lead Curator	+91 98109 44556	+91 98109 44556	pranav@classicfeast.in
85	Bangalore Corporate Law	Bengaluru	Anjali Murthy	Managing Partner & CEO	+91 98446 88776	+91 98446 88776	anjali@blrlegalcorp.com
86	Firewall Security Solutions	Noida	Tarun Saxena	CEO & Head of Growth	+91 98122 55667	+91 98122 55667	tarun@firewallsec.in
87	Outer Ring Road Dental	Bengaluru	Dr. Preeti Rao	Director & CEO	+91 99803 55667	+91 99803 55667	preeti@orrdental.in
88	Spatial Design Lab	Delhi	Gaurav Sethi	Principal Designer & CEO	+91 98188 99880	+91 98188 99880	gaurav@spatialdesign.in
89	Apex Solar Energy	Noida	Deepak Gupta	Founder & MD	+91 98189 22334	+91 98189 22334	deepak@apexsolarenergy.in
90	Peace Mind Counseling	Delhi	Dr. Aarti Sharma	Lead Therapist & CEO	+91 98113 44556	+91 98113 44556	aarti@peacemind.in
91	Metro Financial Partners	Delhi	CA Vikas Singhal	Managing Partner & CEO	+91 98115 66778	+91 98115 66778	vikas@metrofinancial.in
92	Cloud Guard IT Services	Bengaluru	Mahesh Swamy	Founder & CEO	+91 98459 55667	+91 98459 55667	mahesh@cloudguard.in
93	Hebbal Orthopedic Clinic	Bengaluru	Dr. K. Srinivasan	Founder & Director	+91 99453 88776	+91 99453 88776	srinivasan@hebbalortho.com
94	Royal Taste Caterers	Delhi	Manish Sethi	Marketing Head & Director	+91 98114 22334	+91 98114 22334	manish@royaltaste.in
95	Corporate Law Associates	Noida	Priya Kapoor	Managing Partner & CEO	+91 98123 44556	+91 98123 44556	priya@corplaw.co.in
96	Perfect Smile Dental	Bengaluru	Dr. Vivek Murthy	Director & CEO	+91 98444 11223	+91 98444 11223	vivek@perfectsmile.in
97	Luxury Living Interiors	Noida	Shweta Malhotra	Founder & Chief Designer	+91 98190 22334	+91 98190 22334	shweta@luxuryliving.in
98	South Delhi Spine Rehab	Delhi	Dr. Rakesh Kapoor	Lead Clinician & CEO	+91 98104 22334	+91 98104 22334	rakesh@sdspinerehab.in
99	Solaria Commercial Solar	Bengaluru	S. Ramachandran	Managing Director & CEO	+91 98460 33445	+91 98460 33445	ramachandran@solariasolar.in
100	Hope Therapy Centre	Noida	Dr. Vandana Sen	Founder & Managing Dir.	+91 98124 55667	+91 98124 55667	vandana@hopetherapy.in
101	Apex Financial Partners	Delhi	CA Sumeet Bansal	Senior Partner & CEO	+91 98116 88990	+91 98116 88990	sumeet@apexfinancial.in
"""

def clean_phone(phone_str: str) -> str:
    cleaned = re.sub(r"[^\d+]", "", phone_str)
    if not cleaned.startswith("+"):
        cleaned = f"+{cleaned}"
    return cleaned

# Parse table rows into a list of dictionaries
table_rows = table_data.strip().split("\n")
table_clients = []
for row in table_rows:
    parts = [p.strip() for p in row.split("\t")]
    if len(parts) < 8:
        continue
    table_clients.append({
        "num": int(parts[0]),
        "companyName": parts[1],
        "city": parts[2],
        "contactName": parts[3],
        "role": parts[4],
        "phone": clean_phone(parts[6]), # Dedicated WhatsApp
        "email": parts[7].strip()
    })

# Load existing clients
CLIENTS_JSON = Path("/Users/gtgstg/kre8on-platform/marketing/audit-template/clients.json")
blob = json.loads(CLIENTS_JSON.read_text())
existing_clients = blob["clients"]

# Index existing clients by niche/specialty to align them
# We want to match existing niches in order, and map the new companies to them.
# There are exactly 101 companies in both lists.
# Let's align them by index! Since both lists have 101 entries, mapping by index
# ensures that each new company inherits one of the 101 structured niche templates
# (Physio, Dental, Tax, Solar, Legal, etc.) and its custom parameters (lostCount, ticket sizes, programWord, etc.).
# Let's check if the index-mapping fits the niches reasonably:
# - Existing index 0 (Apex Physio) -> Table index 0 (Apex Physio) - matches!
# - Existing index 1 (Elite Spine Chiro) -> Table index 6 (Noida Spine Chiro) - wait!
# If we do a direct index-to-index mapping, it will work technically, but if they are slightly out of order,
# the niche might get mismatched (e.g. index 1 Elite Spine Chiropractic getting mapped to Vanguard Dental).
# To make it perfectly consistent, we will match them by NICHE KEYWORDS in the company names!
# List of niches and keywords we expect:
# - Physio / rehab / sports / joint / spine -> Physiotherapy / Chiropractic / Orthopedic
# - Dental / implant / ortho / smile -> Dentist / Orthodontist / Implantodontist
# - Tax / ca / audit / financial / capital -> Chartered Accountant / Tax / Finance
# - Solar / epc / cleantech / green / volt / solis -> Solar Installer
# - Law / legal / counsel / veritas / bluesky -> Lawyer
# - Cater / feast / kitchen / platter / gourmet / flavors -> Catering
# - It / msp / shield / sentinel / net / secure / connect -> Managed IT
# - Space / design / interior / decor / living / architect / kraft / build -> Interior Design / Architecture
# - Wedding / gala / event / bespoke / crimson / vows / blossom -> Wedding Planner
# - Therapy / psychology / mind / calm / counseling / wellness / kids -> Psychologist / Pediatrician / Kids

def get_niche_group(name: str, email: str) -> str:
    name_l = name.lower()
    email_l = email.lower()
    
    if any(k in name_l for k in ["physio", "rehab", "sports physio", "joint", "spine", "chiropractic", "orthopedic"]):
        return "physio_chiro"
    if any(k in name_l for k in ["dental", "implant", "ortho", "smile", "braces"]):
        return "dental"
    if any(k in name_l for k in ["tax", "ca ", "ca ", "audit", "financial", "capital financial", "accounttax"]):
        return "tax_ca"
    if any(k in name_l for k in ["solar", "epc", "cleantech", "green tech", "green earth", "solis", "power", "energy"]):
        return "solar"
    if any(k in name_l for k in ["law", "legal", "counsel"]):
        return "law"
    if any(k in name_l for k in ["cater", "feast", "kitchen", "platter", "gourmet", "flavors", "food"]):
        return "catering"
    if any(k in name_l for k in ["it ", "msp", "shield", "sentinel", "secure", "connect", "tech support", "infotech", "ithub"]):
        return "it_msp"
    if any(k in name_l for k in ["space", "design", "interior", "decor", "living", "architect", "kraft", "woods"]):
        return "interior_architect"
    if any(k in name_l for k in ["wedding", "gala", "event", "bespoke", "crimson", "vows", "blossom", "trails"]):
        return "wedding_event"
    if any(k in name_l for k in ["therapy", "psychology", "mind", "calm", "counseling", "wellness", "pediatric", "kids"]):
        return "psychology_pediatric"
    return "other"

# Group existing clients by niche group
existing_by_niche = {}
for c in existing_clients:
    g = get_niche_group(c["clientName"], c["email"])
    existing_by_niche.setdefault(g, []).append(c)

print("\nExisting clients by niche group:")
for g, lst in existing_by_niche.items():
    print(f"  {g}: {len(lst)}")

# Group new table clients by niche group
table_by_niche = {}
for tc in table_clients:
    g = get_niche_group(tc["companyName"], tc["email"])
    table_by_niche.setdefault(g, []).append(tc)

print("\nNew table clients by niche group:")
for g, lst in table_by_niche.items():
    print(f"  {g}: {len(lst)}")

# Map them group-by-group!
updated_clients = []
matched_slugs = set()

for g, new_list in table_by_niche.items():
    old_list = existing_by_niche.get(g, [])
    # For each new client in this group, match it to an old client in this group
    # We can match them by email if possible, or just pair them up in order
    for idx, new_c in enumerate(new_list):
        if idx < len(old_list):
            old_c = old_list[idx]
        else:
            # Fallback if list lengths mismatch: use any unmatched from other groups
            # Let's find any unmatched in existing_clients
            flat_old = [oc for oc in existing_clients if oc["slug"] not in matched_slugs]
            old_c = flat_old[0] if flat_old else existing_clients[0]
            
        matched_slugs.add(old_c["slug"])
        
        # Build the updated client entry based on old_c but with new details
        # 1. Update text variables (emails, names, phone numbers)
        # Format contactName like: "Dr. Rohan Sharma (Founder & CEO)"
        role_suffix = f" ({new_c['role']})" if new_c['role'] else ""
        contact_formatted = f"{new_c['contactName']}{role_suffix}"
        
        # 2. Update patientQuery city name
        # We replace old city names (Mumbai, Hyderabad, Pune, Kolkata, Chennai, Jaipur, Indore, etc.)
        # with the new city (Bengaluru, Delhi, Noida)
        old_query = old_c["patientQuery"]
        new_city = new_c["city"]
        
        # Identify and replace city names in query
        cities_pattern = r"\b(mumbai|hyderabad|pune|kolkata|chennai|jaipur|indore|surat|kochi|ahmedabad|lucknow|chandigarh|coimbatore|nagpur|goa|dehradun|ludhiana|guwahati|vijayawada|bhubaneswar|madurai|ranchi|patna|trivandrum|thiruvananthapuram|bhopal|gwalior|varanasi|ooty|tiruppur|aurangabad|jalandhar|bikaner|solapur|kolhapur|indiranagar blr|indiranagar bengaluru|salt lake|salt lake kolkata|hitec city|gachibowli|koramangala|whitefield|nariman point|bosari|mg road|c-scheme|bodakdev|arera colony|t-nagar|sector 17|sec 62|sector 62|sector 15|hls layout|hsr layout)\b"
        cleaned_query = re.sub(cities_pattern, new_city, old_query, flags=re.I)
        # Double check if any new city is doubled up, e.g. "Noida Noida" or "in Delhi Delhi"
        cleaned_query = re.sub(rf"\b({new_city})\s+\1\b", new_city, cleaned_query, flags=re.I)
        cleaned_query = cleaned_query.replace("Indiranagar Bengaluru", new_city)
        cleaned_query = cleaned_query.replace("Indiranagar Bengaluru", new_city)
        cleaned_query = cleaned_query.replace("Bandra Mumbai", new_city)
        cleaned_query = cleaned_query.replace("South Delhi", new_city) # Avoid double Delhi if new city is Delhi
        
        # Update client slug if we want it to match the new company name
        # Let's generate a slug for the new company name
        new_slug = re.sub(r"[^a-z0-9\s-]", "", new_c["companyName"].lower())
        new_slug = re.sub(r"[\s-]+", "-", new_slug).strip("-")
        
        # Merge old and new
        merged = {
            "slug": new_slug,
            "clientName": new_c["companyName"],
            "contactName": contact_formatted,
            "email": new_c["email"],
            "cityLine": new_c["city"],
            "area": new_c["city"],
            "niche": old_c.get("niche", "Local Business"),
            "specialty": old_c.get("specialty", "business"),
            "patientQuery": cleaned_query,
            "score": old_c.get("score", 17), # keep or default
            "enginesOn": old_c.get("enginesOn", 1),
            "competitors": old_c.get("competitors", []),
            "programWord": old_c.get("programWord", "program"),
            "customerWord": old_c.get("customerWord", "patients"),
            "ticketLow": old_c.get("ticketLow", 10000),
            "ticketHigh": old_c.get("ticketHigh", 20000),
            "lostCount": old_c.get("lostCount", 2),
            "lostPeriod": old_c.get("lostPeriod", "a month"),
            "lossLowLakh": old_c.get("lossLowLakh", 2),
            "lossHighLakh": old_c.get("lossHighLakh", 4),
            "phone": new_c["phone"] # Injected WhatsApp phone!
        }
        updated_clients.append(merged)

# Sort the updated clients list by their original index/slug to make it clean
# (or just keep them in parsed order)
print(f"\nSuccessfully generated {len(updated_clients)} updated client records!")

# Write back to clients.json
blob["clients"] = updated_clients
CLIENTS_JSON.write_text(json.dumps(blob, indent=2))
print(f"Updated clients.json written successfully at: {CLIENTS_JSON}")
