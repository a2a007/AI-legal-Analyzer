from FlagEmbedding import BGEM3FlagModel

def test_bge():
    model = BGEM3FlagModel('BAAI/bge-m3', use_fp16=False) 

    queries = ["What is the liability cap?"]
    documents = [
        "The confidentiality period lasts for 2 years.", 
        "Liability is limited to 1.5x the total fees paid.", 
        "This agreement is governed by the laws of New York."
    ]

    embeddings_1 = model.encode(queries, batch_size=12, max_length=8192)['dense_vecs']
    embeddings_2 = model.encode(documents)['dense_vecs']

    similarity = embeddings_1 @ embeddings_2.T
    print(similarity)

if __name__ == "__main__":
    test_bge()