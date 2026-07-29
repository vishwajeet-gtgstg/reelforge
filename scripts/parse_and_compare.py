import json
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

# Load existing clients
CLIENTS_JSON = Path("/Users/gtgstg/kre8on-platform/marketing/audit-template/clients.json")
blob = json.loads(CLIENTS_JSON.read_text())
existing_clients = blob["clients"]

# Index existing clients by email
existing_by_email = {c["email"].strip().lower(): c for c in existing_clients}

print(f"Loaded {len(existing_clients)} existing clients from clients.json")

# Parse user table
table_rows = table_data.strip().split("\n")
matched_count = 0
not_matched_emails = []

matched_emails = []
for row in table_rows:
    parts = [p.strip() for p in row.split("\t")]
    if len(parts) < 8:
        continue
    num = parts[0]
    name = parts[1]
    city = parts[2]
    contact = parts[3]
    role = parts[4]
    phone = parts[5]
    whatsapp = parts[6]
    email = parts[7].lower().strip()
    
    if email in existing_by_email:
        matched_count += 1
        matched_emails.append(email)
    else:
        not_matched_emails.append((email, name))

print(f"Matched by email: {matched_count} / {len(table_rows)}")
print("Matched emails:", matched_emails)
print(f"Not matched count: {len(not_matched_emails)}")
if not_matched_emails:
    print("Sample not matched:", not_matched_emails[:10])
